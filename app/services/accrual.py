from datetime import date, timedelta
from decimal import Decimal

from app.domain.accrual import daily_interest, days_between, late_interest_by_day
from app.domain.amortization import add_months
from app.domain.enums import AccrualKind, Concept, LoanStatus, PaymentStatus
from app.domain.money import ZERO
from app.domain.rates import effective_annual_percent
from app.models import Installment, InterestAccrual, Loan
from app.services import accounting
from app.services.usury import UsuryTable

CLOSED_STATUSES = {LoanStatus.PAGADO, LoanStatus.CASTIGADO}


def period_start(loan: Loan, installment: Installment) -> date:
    return add_months(loan.disbursement_date, installment.number - 1)


def accrued_amount(installment: Installment, late: bool, up_to: date | None = None) -> Decimal:
    return sum(
        (
            accrual.amount
            for accrual in installment.accruals
            if (accrual.kind == AccrualKind.MORA) == late and (up_to is None or accrual.accrual_date <= up_to)
        ),
        ZERO,
    )


def pending_current(loan: Loan, installment: Installment, as_of: date) -> list[tuple[date, Decimal]]:
    start = period_start(loan, installment)
    end = min(as_of, installment.due_date)
    total = accrued_amount(installment, late=False)
    if total >= installment.interest or end <= start:
        return []

    recorded = {a.accrual_date for a in installment.accruals if a.kind == AccrualKind.CORRIENTE}
    rows = []
    for day in days_between(start + timedelta(days=1), end):
        if day in recorded:
            continue
        portion = daily_interest(installment.interest, start, installment.due_date, day)
        amount = min(portion, installment.interest - total)
        if amount > 0:
            rows.append((day, amount))
            total += amount
    return rows


def capital_paid_before(installment: Installment, day: date) -> Decimal:
    return sum(
        (
            allocation.amount
            for allocation in installment.allocations
            if allocation.concept == Concept.CAPITAL
            and allocation.payment.status != PaymentStatus.ANULADO
            and allocation.payment.payment_date < day
        ),
        ZERO,
    )


def pending_late(
    loan: Loan, installment: Installment, as_of: date, usury: UsuryTable
) -> list[tuple[date, Decimal]]:
    if as_of <= installment.due_date:
        return []

    recorded = {a.accrual_date: a.amount for a in installment.accruals if a.kind == AccrualKind.MORA}
    balances = []
    for day in days_between(installment.due_date + timedelta(days=1), as_of):
        overdue = installment.principal - capital_paid_before(installment, day)
        if overdue > 0 or day in recorded:
            balances.append((day, max(overdue, ZERO)))

    if all(day in recorded for day, _ in balances):
        return []

    loan_ea = effective_annual_percent(loan.rate_percent, loan.rate_type)
    return late_interest_by_day(balances, loan_ea, usury.percent_on, recorded)


def record_accrual(
    loan: Loan, installment: Installment, day: date, kind: AccrualKind, amount: Decimal
) -> InterestAccrual:
    entry = accounting.accrual_entry(loan, day, kind, amount)
    accrual = InterestAccrual(accrual_date=day, kind=kind, amount=amount, journal_entry=entry)
    installment.accruals.append(accrual)
    return accrual


def accrue_loan(loan: Loan, as_of: date, usury: UsuryTable) -> int:
    if loan.status in CLOSED_STATUSES:
        return 0

    created = 0
    for installment in loan.installments:
        for day, amount in pending_current(loan, installment, as_of):
            record_accrual(loan, installment, day, AccrualKind.CORRIENTE, amount)
            created += 1
        for day, amount in pending_late(loan, installment, as_of, usury):
            record_accrual(loan, installment, day, AccrualKind.MORA, amount)
            created += 1
    return created
