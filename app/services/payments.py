import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.domain.allocation import Applied, Due, allocate
from app.domain.amortization import build_schedule
from app.domain.enums import AccrualKind, Concept, InstallmentStatus, LoanStatus, PaymentStatus
from app.domain.money import ZERO
from app.domain.rates import HUNDRED, monthly_rate
from app.errors import BusinessRuleError, ConflictError
from app.extensions import db
from app.models import Installment, Loan, Payment, PaymentAllocation
from app.services import accounting
from app.services.accrual import accrue_loan, accrued_amount, record_accrual
from app.services.clock import today
from app.services.portfolio import (
    late_balance,
    load_loan,
    refresh_client_risk,
    refresh_loan_status,
    update_installment_status,
)
from app.services.usury import UsuryTable

logger = logging.getLogger(__name__)

PAID_FIELDS = {
    Concept.SEGURO: "insurance_paid",
    Concept.OTROS: "other_paid",
    Concept.MORA: "late_interest_paid",
    Concept.CORRIENTE: "interest_paid",
    Concept.CAPITAL: "principal_paid",
}


@dataclass
class PaymentResult:
    payment: Payment
    replayed: bool


def find_applied(method, reference: str) -> Payment | None:
    return db.session.scalar(
        select(Payment).where(
            Payment.method == method,
            Payment.reference == reference,
            Payment.status == PaymentStatus.APLICADO,
        )
    )


def replay_or_conflict(existing: Payment, loan_id: int, amount: Decimal) -> PaymentResult:
    if existing.loan_id == loan_id and existing.amount == amount:
        logger.info("payment_replayed", extra={"context": {"payment_id": existing.id}})
        return PaymentResult(existing, replayed=True)
    raise ConflictError(
        "This reference was already used by a payment with different data", code="reference_conflict"
    )


def validate_payment_date(loan: Loan, day: date) -> None:
    if day > today():
        raise BusinessRuleError("Payment date cannot be in the future", code="invalid_date")
    if day < loan.disbursement_date:
        raise BusinessRuleError("Payment date is before the disbursement", code="invalid_date")

    applied_dates = [p.payment_date for p in loan.payments if p.status == PaymentStatus.APLICADO]
    late_dates = [
        accrual.accrual_date
        for installment in loan.installments
        for accrual in installment.accruals
        if accrual.kind == AccrualKind.MORA
    ]
    if day < max(applied_dates + late_dates, default=day):
        raise BusinessRuleError(
            "Payment date is earlier than movements already recorded for this loan", code="backdated_payment"
        )


def installment_dues(installment: Installment) -> list[Due]:
    balances = {
        Concept.SEGURO: installment.insurance - installment.insurance_paid,
        Concept.OTROS: installment.other_charges - installment.other_paid,
        Concept.MORA: late_balance(installment),
        Concept.CORRIENTE: installment.interest - installment.interest_paid,
        Concept.CAPITAL: installment.principal - installment.principal_paid,
    }
    return [
        Due(concept, amount, order=installment.number, target=installment)
        for concept, amount in balances.items()
        if amount > 0
    ]


def add_allocation(payment: Payment, item: Applied) -> None:
    allocation = PaymentAllocation(concept=item.concept, amount=item.amount)
    if item.concept == Concept.COSTAS:
        allocation.legal_cost = item.target
        item.target.amount_paid += item.amount
    else:
        allocation.installment = item.target
        field = PAID_FIELDS[item.concept]
        setattr(item.target, field, getattr(item.target, field) + item.amount)
    payment.allocations.append(allocation)


def recognize_early_interest(loan: Loan, installment: Installment, day: date) -> None:
    missing = installment.interest_paid - accrued_amount(installment, late=False)
    if missing > 0:
        record_accrual(loan, installment, day, AccrualKind.CORRIENTE_ANTICIPADA, missing)


def reschedule(loan: Loan, installments: list[Installment], balance: Decimal) -> None:
    if balance == 0:
        for installment in installments:
            loan.installments.remove(installment)
        return

    rows = build_schedule(
        principal=balance,
        rate=monthly_rate(loan.rate_percent, loan.rate_type),
        due_dates=[installment.due_date for installment in installments],
        amortization_type=loan.amortization_type,
        insurance_rate=loan.insurance_rate_percent / HUNDRED,
        first_number=installments[0].number,
    )
    for installment, row in zip(installments, rows, strict=True):
        installment.principal = row.principal
        installment.interest = row.interest
        installment.insurance = row.insurance
        installment.closing_balance = row.balance


def apply_payment(loan: Loan, payment: Payment) -> None:
    day = payment.payment_date
    pending = [i for i in loan.installments if i.status != InstallmentStatus.PAGADA]
    due = [i for i in pending if i.due_date <= day]
    upcoming = next((i for i in pending if i.due_date > day), None)
    future = [i for i in pending if upcoming and i.due_date > upcoming.due_date]

    first_dues = [
        Due(Concept.COSTAS, cost.amount - cost.amount_paid, order=cost.id, target=cost)
        for cost in loan.legal_costs
        if cost.amount > cost.amount_paid
    ]
    for installment in due:
        first_dues += installment_dues(installment)

    applied, remaining = allocate(payment.amount, first_dues)
    if upcoming and remaining > 0:
        advance, remaining = allocate(remaining, installment_dues(upcoming))
        applied += advance

    prepayment_limit = sum((i.principal for i in future), ZERO)
    if remaining > prepayment_limit:
        maximum = payment.amount - remaining + prepayment_limit
        raise BusinessRuleError(
            "Payment exceeds the total outstanding balance",
            code="overpayment",
            details={"maximum_amount": str(maximum)},
        )

    for item in applied:
        add_allocation(payment, item)

    for installment in due + ([upcoming] if upcoming else []):
        recognize_early_interest(loan, installment, day)
        update_installment_status(installment, day)

    if remaining > 0:
        payment.allocations.append(PaymentAllocation(concept=Concept.ABONO_CAPITAL, amount=remaining))
        upcoming.closing_balance = prepayment_limit - remaining
        reschedule(loan, future, prepayment_limit - remaining)

    loan.outstanding_principal -= sum(
        (a.amount for a in payment.allocations if a.concept in (Concept.CAPITAL, Concept.ABONO_CAPITAL)),
        ZERO,
    )


def register_payment(loan_id: int, request) -> PaymentResult:
    loan = load_loan(loan_id, lock=True)
    existing = find_applied(request.method, request.reference)
    if existing:
        return replay_or_conflict(existing, loan_id, request.amount)

    day = request.payment_date or today()
    validate_payment_date(loan, day)
    if loan.status in (LoanStatus.PAGADO, LoanStatus.CASTIGADO):
        message = f"Loan is {loan.status.value} and does not accept payments"
        raise BusinessRuleError(message, code="closed_loan")

    accrue_loan(loan, day, UsuryTable.load())
    payment = Payment(
        payment_date=day,
        amount=request.amount,
        reference=request.reference,
        method=request.method,
        status=PaymentStatus.APLICADO,
    )
    loan.payments.append(payment)

    try:
        apply_payment(loan, payment)
        db.session.flush()
        accounting.collection_entry(loan, payment, day)
        refresh_loan_status(loan, today())
        refresh_client_risk(loan.client, today())
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = find_applied(request.method, request.reference)
        if existing is None:
            raise
        return replay_or_conflict(existing, loan_id, request.amount)

    logger.info(
        "payment_applied",
        extra={"context": {"loan_id": loan.id, "payment_id": payment.id, "amount": payment.amount}},
    )
    return PaymentResult(payment, replayed=False)
