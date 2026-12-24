from collections.abc import Iterable
from decimal import Decimal

from app.domain.money import ZERO
from app.domain.rates import HUNDRED, effective_annual_percent, monthly_rate
from app.models import Loan, Payment

SIX_PLACES = Decimal("0.000001")


def percent(value: Decimal) -> Decimal:
    return value.quantize(SIX_PLACES)


def rate_summary(rate_percent: Decimal, rate_type) -> dict:
    return {
        "rate_type": rate_type,
        "rate_percent": percent(rate_percent),
        "monthly_rate_percent": percent(monthly_rate(rate_percent, rate_type) * HUNDRED),
        "effective_annual_percent": percent(effective_annual_percent(rate_percent, rate_type)),
    }


def totals(rows: Iterable) -> dict:
    rows = list(rows)
    principal = sum((row.principal for row in rows), ZERO)
    interest = sum((row.interest for row in rows), ZERO)
    insurance = sum((row.insurance for row in rows), ZERO)
    return {
        "principal": principal,
        "interest": interest,
        "insurance": insurance,
        "total_to_pay": principal + interest + insurance,
    }


def schedule_row(row, balance: Decimal) -> dict:
    return {
        "number": row.number,
        "due_date": row.due_date,
        "principal": row.principal,
        "interest": row.interest,
        "insurance": row.insurance,
        "total": row.total,
        "balance": balance,
    }


def loan_detail(loan: Loan) -> dict:
    return {
        "id": loan.id,
        "client_id": loan.client_id,
        "status": loan.status,
        "requested_amount": loan.requested_amount,
        "approved_amount": loan.approved_amount,
        "outstanding_principal": loan.outstanding_principal,
        **rate_summary(loan.rate_percent, loan.rate_type),
        "term_months": loan.term_months,
        "amortization_type": loan.amortization_type,
        "insurance_rate_percent": loan.insurance_rate_percent,
        "disbursement_date": loan.disbursement_date,
        "totals": totals(loan.installments),
        "schedule": [schedule_row(row, row.closing_balance) for row in loan.installments],
    }


def payment_detail(payment: Payment, replayed: bool) -> dict:
    allocations = []
    by_concept: dict[str, Decimal] = {}
    for item in payment.allocations:
        allocations.append(
            {
                "concept": item.concept,
                "amount": item.amount,
                "installment_number": item.installment.number if item.installment else None,
                "legal_cost_id": item.legal_cost_id,
            }
        )
        by_concept[item.concept] = by_concept.get(item.concept, ZERO) + item.amount

    return {
        "payment": {
            "id": payment.id,
            "loan_id": payment.loan_id,
            "amount": payment.amount,
            "payment_date": payment.payment_date,
            "method": payment.method,
            "reference": payment.reference,
            "status": payment.status,
        },
        "replayed": replayed,
        "applied_by_concept": by_concept,
        "allocations": allocations,
        "loan": {
            "status": payment.loan.status,
            "outstanding_principal": payment.loan.outstanding_principal,
        },
    }
