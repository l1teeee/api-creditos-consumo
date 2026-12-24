from datetime import date

from app.domain.enums import InstallmentStatus, LoanStatus, PaymentStatus
from app.domain.money import ZERO
from app.errors import BusinessRuleError
from app.models import Installment, Loan
from app.services.accrual import CLOSED_STATUSES, accrued_amount, pending_current, pending_late
from app.services.portfolio import ACTIVE_STATUSES, days_past_due, scheduled_balance
from app.services.usury import UsuryTable


def validate_statement_date(loan: Loan, as_of: date) -> None:
    applied_dates = [p.payment_date for p in loan.payments if p.status == PaymentStatus.APLICADO]
    if as_of < max([loan.disbursement_date, *applied_dates]):
        raise BusinessRuleError(
            "Statement date cannot be earlier than the last movement of the loan", code="invalid_date"
        )


def installment_detail(loan: Loan, installment: Installment, as_of: date, usury: UsuryTable) -> dict:
    current_accrued = accrued_amount(installment, late=False, up_to=as_of)
    late_accrued = accrued_amount(installment, late=True, up_to=as_of)
    if loan.status not in CLOSED_STATUSES:
        current_accrued += sum((amount for _, amount in pending_current(loan, installment, as_of)), ZERO)
        late_accrued += sum((amount for _, amount in pending_late(loan, installment, as_of, usury)), ZERO)

    late_due = max(late_accrued - installment.late_interest_paid, ZERO)
    overdue = installment.status != InstallmentStatus.PAGADA and installment.due_date < as_of
    return {
        "number": installment.number,
        "due_date": installment.due_date,
        "principal": installment.principal,
        "interest": installment.interest,
        "insurance": installment.insurance,
        "other_charges": installment.other_charges,
        "total": installment.principal
        + installment.interest
        + installment.insurance
        + installment.other_charges,
        "closing_balance": installment.closing_balance,
        "status": installment.status,
        "paid_on": installment.paid_on,
        "paid": {
            "principal": installment.principal_paid,
            "interest": installment.interest_paid,
            "insurance": installment.insurance_paid,
            "late_interest": installment.late_interest_paid,
        },
        "balance_due": scheduled_balance(installment) + late_due,
        "late_interest_due": late_due,
        "accrued_unpaid_interest": max(current_accrued - installment.interest_paid, ZERO),
        "days_late": (as_of - installment.due_date).days if overdue else 0,
    }


def build_statement(loan: Loan, as_of: date) -> dict:
    validate_statement_date(loan, as_of)
    usury = UsuryTable.load()
    overdue_days = days_past_due(loan, as_of)
    in_arrears = loan.status in ACTIVE_STATUSES and overdue_days > 0
    details = [installment_detail(loan, installment, as_of, usury) for installment in loan.installments]
    paid = [item for item in details if item["status"] == InstallmentStatus.PAGADA]
    pending = [item for item in details if item["status"] != InstallmentStatus.PAGADA]
    overdue = [item for item in pending if item["days_late"] > 0]
    due_today = [item for item in pending if item["due_date"] == as_of]
    costs_due = sum((cost.amount - cost.amount_paid for cost in loan.legal_costs), ZERO)

    return {
        "as_of": as_of,
        "loan": {
            "id": loan.id,
            "client_id": loan.client_id,
            "status": LoanStatus.EN_MORA if in_arrears else loan.status,
            "approved_amount": loan.approved_amount,
            "rate_type": loan.rate_type,
            "rate_percent": loan.rate_percent,
            "term_months": loan.term_months,
            "amortization_type": loan.amortization_type,
            "disbursement_date": loan.disbursement_date,
        },
        "summary": {
            "principal_balance": loan.outstanding_principal,
            "accrued_unpaid_interest": sum((item["accrued_unpaid_interest"] for item in details), ZERO),
            "days_past_due": overdue_days,
            "late_interest_due": sum((item["late_interest_due"] for item in details), ZERO),
            "legal_costs_due": costs_due,
            "amount_to_get_current": sum((item["balance_due"] for item in overdue + due_today), ZERO)
            + costs_due,
        },
        "paid_installments": paid,
        "pending_installments": pending,
    }
