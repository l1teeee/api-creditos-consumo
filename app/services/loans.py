import logging
from datetime import date
from decimal import Decimal

from flask import current_app
from sqlalchemy import select

from app.domain.amortization import ScheduleRow, build_schedule, monthly_due_dates
from app.domain.enums import InstallmentStatus, LoanStatus
from app.domain.money import ZERO, money
from app.domain.rates import HUNDRED, effective_annual_percent, monthly_rate
from app.errors import BusinessRuleError, NotFoundError
from app.extensions import db
from app.models import Client, Installment, LegalCost, Loan
from app.services import accounting
from app.services.clock import today
from app.services.portfolio import ACTIVE_STATUSES, days_past_due, load_loan, refresh_loan_status
from app.services.usury import UsuryTable

logger = logging.getLogger(__name__)


def schedule_for(terms, start: date) -> list[ScheduleRow]:
    return build_schedule(
        principal=terms.amount,
        rate=monthly_rate(terms.rate_percent, terms.rate_type),
        due_dates=monthly_due_dates(start, terms.term_months),
        amortization_type=terms.amortization_type,
        insurance_rate=terms.insurance_rate_percent / HUNDRED,
    )


def committed_installments(client: Client) -> Decimal:
    total = ZERO
    for loan in client.loans:
        if loan.status not in ACTIVE_STATUSES:
            continue
        upcoming = next((i for i in loan.installments if i.status != InstallmentStatus.PAGADA), None)
        if upcoming:
            total += upcoming.principal + upcoming.interest + upcoming.insurance + upcoming.other_charges
    return total


def eligibility_failures(client: Client, first_installment: Decimal) -> list[dict]:
    failures = []
    minimum_score = current_app.config["MIN_CREDIT_SCORE"]
    if client.credit_score <= minimum_score:
        failures.append(
            {"code": "credit_score_too_low", "message": f"Credit score must be greater than {minimum_score}"}
        )
    if any(
        loan.status == LoanStatus.CASTIGADO
        or (loan.status in ACTIVE_STATUSES and days_past_due(loan, today()) > 0)
        for loan in client.loans
    ):
        failures.append({"code": "overdue_loans", "message": "Client has overdue loans"})

    capacity = money(client.monthly_income * current_app.config["MAX_DEBT_RATIO"])
    required = client.monthly_obligations + committed_installments(client) + first_installment
    if required > capacity:
        failures.append(
            {
                "code": "debt_capacity_exceeded",
                "message": f"Monthly debt of {required} exceeds the allowed capacity of {capacity}",
            }
        )
    return failures


def create_loan(request) -> Loan:
    client = db.session.scalar(select(Client).where(Client.id == request.client_id).with_for_update())
    if client is None:
        raise NotFoundError(f"Client {request.client_id} was not found", code="client_not_found")

    disbursement_date = request.disbursement_date or today()
    if disbursement_date > today():
        raise BusinessRuleError("Disbursement date cannot be in the future", code="invalid_date")

    usury = UsuryTable.load().percent_on(disbursement_date, strict=True)
    effective_rate = effective_annual_percent(request.rate_percent, request.rate_type)
    rows = schedule_for(request, disbursement_date)

    failures = eligibility_failures(client, rows[0].total)
    if effective_rate > usury:
        failures.append(
            {
                "code": "usury_rate_exceeded",
                "message": f"Effective annual rate {effective_rate:.2f}% exceeds usury rate {usury:.2f}%",
            }
        )
    if failures:
        raise BusinessRuleError("Loan application rejected", code="loan_rejected", details=failures)

    loan = Loan(
        client=client,
        requested_amount=request.amount,
        approved_amount=request.amount,
        rate_type=request.rate_type,
        rate_percent=request.rate_percent,
        term_months=request.term_months,
        amortization_type=request.amortization_type,
        insurance_rate_percent=request.insurance_rate_percent,
        status=LoanStatus.DESEMBOLSADO,
        disbursement_date=disbursement_date,
        outstanding_principal=request.amount,
        installments=[
            Installment(
                number=row.number,
                due_date=row.due_date,
                principal=row.principal,
                interest=row.interest,
                insurance=row.insurance,
                closing_balance=row.balance,
            )
            for row in rows
        ],
    )
    db.session.add(loan)
    db.session.flush()
    accounting.disbursement_entry(loan, disbursement_date)
    db.session.commit()

    logger.info(
        "loan_created",
        extra={"context": {"loan_id": loan.id, "client_id": client.id, "amount": loan.approved_amount}},
    )
    return loan


def add_legal_cost(loan_id: int, amount: Decimal, description: str, day: date) -> LegalCost:
    loan = load_loan(loan_id, lock=True)
    cost = LegalCost(description=description, amount=amount, incurred_on=day)
    loan.legal_costs.append(cost)
    db.session.flush()
    accounting.legal_cost_entry(loan, cost)
    refresh_loan_status(loan, today())
    db.session.commit()
    return cost
