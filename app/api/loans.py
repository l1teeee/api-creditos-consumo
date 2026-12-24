from flask import Blueprint, request, url_for

from app.api.schemas import LoanRequest, SimulationRequest, StatementQuery
from app.api.serializers import loan_detail, rate_summary, schedule_row, totals
from app.domain.money import money
from app.services.clock import today
from app.services.loans import create_loan, schedule_for
from app.services.portfolio import load_loan
from app.services.statements import build_statement

bp = Blueprint("loans", __name__)


@bp.post("/simulate")
def simulate():
    payload = SimulationRequest.model_validate_json(request.get_data())
    rows = schedule_for(payload, payload.start_date or today())
    return {
        "amount": money(payload.amount),
        **rate_summary(payload.rate_percent, payload.rate_type),
        "term_months": payload.term_months,
        "amortization_type": payload.amortization_type,
        "totals": totals(rows),
        "schedule": [schedule_row(row, row.balance) for row in rows],
    }


@bp.post("")
def create():
    payload = LoanRequest.model_validate_json(request.get_data())
    loan = create_loan(payload)
    headers = {"Location": url_for("loans.statement", loan_id=loan.id)}
    return loan_detail(loan), 201, headers


@bp.get("/<int:loan_id>/statement")
def statement(loan_id: int):
    query = StatementQuery.model_validate(request.args.to_dict())
    return build_statement(load_loan(loan_id), query.as_of or today())
