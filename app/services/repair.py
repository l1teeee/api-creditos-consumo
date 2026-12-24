import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, text

from app.domain.enums import AccrualKind, Concept, EntryType, PaymentStatus
from app.domain.money import ZERO
from app.extensions import db
from app.models import InterestAccrual, JournalEntry, JournalLine, Loan, Payment
from app.services import accounting, audit
from app.services.accrual import accrue_loan, accrued_amount
from app.services.payments import PAID_FIELDS
from app.services.portfolio import (
    load_loan,
    refresh_client_risk,
    refresh_loan_status,
    update_installment_status,
)
from app.services.usury import UsuryTable

ACTOR = "fix_data"

logger = logging.getLogger(__name__)


def unreversed_entries(loan: Loan) -> list[JournalEntry]:
    reversed_ids = select(JournalEntry.reverses_entry_id).where(JournalEntry.reverses_entry_id.is_not(None))
    query = select(JournalEntry).where(
        JournalEntry.loan_id == loan.id,
        JournalEntry.reverses_entry_id.is_(None),
        JournalEntry.id.not_in(reversed_ids),
    )
    return list(db.session.scalars(query.order_by(JournalEntry.id)))


def is_balanced(entry: JournalEntry) -> bool:
    totals = db.session.execute(
        select(func.sum(JournalLine.debit), func.sum(JournalLine.credit)).where(
            JournalLine.entry_id == entry.id
        )
    ).one()
    return totals[0] == totals[1]


def annul_duplicates(loan: Loan, day: date, report: dict) -> list[Payment]:
    annulled = []
    groups: defaultdict[tuple[str, str, Decimal], list[Payment]] = defaultdict(list)
    for payment in loan.payments:
        if payment.status == PaymentStatus.APLICADO:
            groups[(payment.method, payment.reference, payment.amount)].append(payment)

    for original, *duplicates in groups.values():
        for payment in duplicates:
            payment.status = PaymentStatus.ANULADO
            for entry in unreversed_entries(loan):
                if entry.payment_id == payment.id and entry.entry_type == EntryType.RECAUDO:
                    accounting.reversal_entry(loan, entry, day, f"Anulación pago duplicado {payment.id}")
            if any(a.concept == Concept.ABONO_CAPITAL for a in payment.allocations):
                report["manual_review"].append(
                    f"Loan {loan.id}: payment {payment.id} had a prepayment, check the schedule"
                )
            audit.record(
                ACTOR,
                "ANNUL_DUPLICATE_PAYMENT",
                "payments",
                payment.id,
                f"Duplicate of payment {original.id}",
                before={"status": PaymentStatus.APLICADO.value, "amount": payment.amount},
                after={"status": PaymentStatus.ANULADO.value},
            )
            report["annulled_payments"].append(payment.id)
            annulled.append(payment)
    return annulled


def reverse_early_interest(loan: Loan, annulled: list[Payment], day: date, report: dict) -> None:
    for payment in annulled:
        for allocation in payment.allocations:
            if allocation.concept != Concept.CORRIENTE:
                continue
            installment = allocation.installment
            early = [
                accrual
                for accrual in installment.accruals
                if accrual.kind == AccrualKind.CORRIENTE_ANTICIPADA
                and accrual.accrual_date == payment.payment_date
            ]
            for accrual in early:
                if installment.interest_paid >= accrued_amount(installment, late=False):
                    break
                reason = f"Reverso causación anticipada del pago {payment.id}"
                accounting.reversal_entry(loan, accrual.journal_entry, day, reason)
                audit.record(
                    ACTOR,
                    "REVERSE_EARLY_ACCRUAL",
                    "interest_accruals",
                    accrual.id,
                    reason,
                    before={"amount": accrual.amount, "accrual_date": accrual.accrual_date},
                )
                installment.accruals.remove(accrual)
                report["reversed_accruals"] += 1


def rebuild_balances(loan: Loan, day: date, report: dict) -> None:
    valid = [p for p in loan.payments if p.status == PaymentStatus.APLICADO]
    paid: defaultdict[tuple[int, str], Decimal] = defaultdict(lambda: ZERO)
    costs: defaultdict[int, Decimal] = defaultdict(lambda: ZERO)
    capital = ZERO
    for allocation in (a for payment in valid for a in payment.allocations):
        if allocation.concept == Concept.COSTAS:
            costs[allocation.legal_cost_id] += allocation.amount
        elif allocation.concept == Concept.ABONO_CAPITAL:
            capital += allocation.amount
        else:
            paid[(allocation.installment_id, PAID_FIELDS[allocation.concept])] += allocation.amount
            if allocation.concept == Concept.CAPITAL:
                capital += allocation.amount

    for installment in loan.installments:
        before, after = {}, {}
        for field in PAID_FIELDS.values():
            expected = paid[(installment.id, field)]
            if getattr(installment, field) != expected:
                before[field], after[field] = getattr(installment, field), expected
                setattr(installment, field, expected)
        if after:
            update_installment_status(installment, installment.paid_on or day)
            audit.record(
                ACTOR,
                "REBUILD_INSTALLMENT",
                "installments",
                installment.id,
                "Paid amounts did not match valid payment allocations",
                before,
                after,
            )

    for cost in loan.legal_costs:
        if cost.amount_paid != costs[cost.id]:
            audit.record(
                ACTOR,
                "REBUILD_LEGAL_COST",
                "legal_costs",
                cost.id,
                "Paid amount did not match valid payment allocations",
                before={"amount_paid": cost.amount_paid},
                after={"amount_paid": costs[cost.id]},
            )
            cost.amount_paid = costs[cost.id]

    expected_principal = loan.approved_amount - capital
    if loan.outstanding_principal != expected_principal:
        audit.record(
            ACTOR,
            "REBUILD_BALANCE",
            "loans",
            loan.id,
            "Outstanding principal did not match valid payment allocations",
            before={"outstanding_principal": loan.outstanding_principal},
            after={"outstanding_principal": expected_principal},
        )
        loan.outstanding_principal = expected_principal
        report["rebuilt_loans"].append(loan.id)


def replacement_for(loan: Loan, entry: JournalEntry, day: date) -> Callable[[], JournalEntry] | None:
    if entry.entry_type == EntryType.DESEMBOLSO:
        return lambda: accounting.disbursement_entry(loan, day)

    if entry.entry_type == EntryType.RECAUDO and entry.payment:
        payment = entry.payment
        if sum((a.amount for a in payment.allocations), ZERO) != payment.amount:
            return None
        return lambda: accounting.collection_entry(loan, payment, day)

    if entry.entry_type == EntryType.CAUSACION:
        accrual = db.session.scalar(
            select(InterestAccrual).where(InterestAccrual.journal_entry_id == entry.id)
        )
        if accrual is None:
            return None

        def repost() -> JournalEntry:
            replacement = accounting.accrual_entry(loan, day, accrual.kind, accrual.amount)
            accrual.journal_entry = replacement
            return replacement

        return repost

    return None


def regenerate_unbalanced(loan: Loan, day: date, report: dict) -> None:
    for entry in unreversed_entries(loan):
        if is_balanced(entry):
            continue

        build = replacement_for(loan, entry, day)
        if build is None:
            report["manual_review"].append(f"Loan {loan.id}: entry {entry.id} must be corrected by hand")
            continue

        accounting.reversal_entry(loan, entry, day, f"Reverso comprobante descuadrado {entry.id}")
        replacement = build()
        db.session.flush()
        audit.record(
            ACTOR,
            "REGENERATE_ENTRY",
            "journal_entries",
            entry.id,
            "Debits and credits did not match",
            after={"replacement_entry_id": replacement.id},
        )
        report["regenerated_entries"].append(entry.id)


def repair_loan(loan_id: int, as_of: date, day: date, usury: UsuryTable, report: dict) -> None:
    loan = load_loan(loan_id, lock=True)
    previous_status = loan.status

    annulled = annul_duplicates(loan, day, report)
    rebuild_balances(loan, day, report)
    reverse_early_interest(loan, annulled, day, report)
    refresh_loan_status(loan, day)
    db.session.flush()
    regenerate_unbalanced(loan, day, report)

    created = accrue_loan(loan, as_of, usury)
    if created:
        report["accrual_rows"] += created
        audit.record(
            ACTOR,
            "ACCRUE_MISSING_DAYS",
            "loans",
            loan.id,
            f"Accrual catch-up up to {as_of}",
            after={"rows": created},
        )

    for installment in loan.installments:
        update_installment_status(installment, day)
    refresh_loan_status(loan, day)
    refresh_client_risk(loan.client, day)
    if loan.status != previous_status:
        audit.record(
            ACTOR,
            "CHANGE_LOAN_STATUS",
            "loans",
            loan.id,
            "Status did not reflect the days past due",
            before={"status": previous_status.value},
            after={"status": loan.status.value},
        )
        report["status_changes"].append(loan.id)


def repair(as_of: date, day: date, dry_run: bool = False) -> dict:
    report = {
        "dry_run": dry_run,
        "as_of": as_of,
        "annulled_payments": [],
        "rebuilt_loans": [],
        "regenerated_entries": [],
        "accrual_rows": 0,
        "reversed_accruals": 0,
        "status_changes": [],
        "manual_review": [],
    }
    usury = UsuryTable.load()
    for loan_id in list(db.session.scalars(select(Loan.id).order_by(Loan.id))):
        try:
            repair_loan(loan_id, as_of, day, usury, report)
            if dry_run:
                db.session.flush()
                db.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                db.session.rollback()
            else:
                db.session.commit()
        except Exception as error:
            db.session.rollback()
            logger.exception("repair_failed", extra={"context": {"loan_id": loan_id}})
            report["manual_review"].append(f"Loan {loan_id}: not repaired ({type(error).__name__})")

    logger.info("repair_finished", extra={"context": {key: report[key] for key in report}})
    return report
