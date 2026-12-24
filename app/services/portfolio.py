from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.domain.enums import InstallmentStatus, LoanStatus, RiskCategory
from app.domain.money import ZERO
from app.errors import NotFoundError
from app.extensions import db
from app.models import Client, Installment, Loan, Payment, PaymentAllocation
from app.services.accrual import accrued_amount

ACTIVE_STATUSES = {
    LoanStatus.DESEMBOLSADO,
    LoanStatus.AL_DIA,
    LoanStatus.EN_MORA,
    LoanStatus.REESTRUCTURADO,
}
MAX_ID = 2**63 - 1
RISK_LIMITS = [(30, RiskCategory.A), (60, RiskCategory.B), (90, RiskCategory.C), (180, RiskCategory.D)]


def load_loan(loan_id: int, lock: bool = False) -> Loan:
    if loan_id > MAX_ID:
        raise NotFoundError(f"Loan {loan_id} was not found", code="loan_not_found")
    query = (
        select(Loan)
        .where(Loan.id == loan_id)
        .options(
            selectinload(Loan.installments).selectinload(Installment.accruals),
            selectinload(Loan.installments)
            .selectinload(Installment.allocations)
            .selectinload(PaymentAllocation.payment),
            selectinload(Loan.payments).selectinload(Payment.allocations),
            selectinload(Loan.legal_costs),
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    loan = db.session.scalar(query)
    if loan is None:
        raise NotFoundError(f"Loan {loan_id} was not found", code="loan_not_found")
    return loan


def scheduled_balance(installment: Installment) -> Decimal:
    return (
        installment.principal
        - installment.principal_paid
        + installment.interest
        - installment.interest_paid
        + installment.insurance
        - installment.insurance_paid
        + installment.other_charges
        - installment.other_paid
    )


def late_balance(installment: Installment) -> Decimal:
    return max(accrued_amount(installment, late=True) - installment.late_interest_paid, ZERO)


def is_settled(installment: Installment) -> bool:
    return scheduled_balance(installment) == 0 and late_balance(installment) == 0


def update_installment_status(installment: Installment, day: date) -> None:
    paid = (
        installment.principal_paid
        + installment.interest_paid
        + installment.insurance_paid
        + installment.other_paid
        + installment.late_interest_paid
    )
    if is_settled(installment):
        installment.status = InstallmentStatus.PAGADA
        installment.paid_on = installment.paid_on or day
    else:
        installment.status = InstallmentStatus.PARCIAL if paid > 0 else InstallmentStatus.PENDIENTE
        installment.paid_on = None


def days_past_due(loan: Loan, as_of: date) -> int:
    overdue = [
        installment.due_date
        for installment in loan.installments
        if installment.due_date < as_of and installment.status != InstallmentStatus.PAGADA
    ]
    return (as_of - min(overdue)).days if overdue else 0


def risk_for(days: int) -> RiskCategory:
    return next((category for limit, category in RISK_LIMITS if days <= limit), RiskCategory.E)


def refresh_loan_status(loan: Loan, as_of: date) -> None:
    if loan.status == LoanStatus.CASTIGADO:
        return
    costs_pending = any(cost.amount_paid < cost.amount for cost in loan.legal_costs)
    if all(i.status == InstallmentStatus.PAGADA for i in loan.installments) and not costs_pending:
        loan.status = LoanStatus.PAGADO
    elif days_past_due(loan, as_of) > 0:
        loan.status = LoanStatus.EN_MORA
    elif loan.status != LoanStatus.REESTRUCTURADO and (
        loan.status != LoanStatus.DESEMBOLSADO or loan.payments
    ):
        loan.status = LoanStatus.AL_DIA


def refresh_client_risk(client: Client, as_of: date) -> None:
    worst = max(
        (days_past_due(loan, as_of) for loan in client.loans if loan.status != LoanStatus.PAGADO),
        default=0,
    )
    client.risk_category = risk_for(worst)
