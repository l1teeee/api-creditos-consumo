import logging
from datetime import date

from sqlalchemy import select

from app.extensions import db
from app.models import Loan
from app.services.accrual import accrue_loan
from app.services.clock import today
from app.services.portfolio import (
    ACTIVE_STATUSES,
    load_loan,
    refresh_client_risk,
    refresh_loan_status,
    update_installment_status,
)
from app.services.usury import UsuryTable

logger = logging.getLogger(__name__)


def run_daily_close(as_of: date) -> dict:
    usury = UsuryTable.load()
    summary = {"as_of": as_of, "loans": 0, "accrual_rows": 0, "status_changes": 0, "failed_loans": []}
    query = select(Loan.id).where(Loan.status.in_(ACTIVE_STATUSES)).order_by(Loan.id)

    for loan_id in list(db.session.scalars(query)):
        try:
            loan = load_loan(loan_id, lock=True)
            previous = loan.status
            created = accrue_loan(loan, as_of, usury)
            for installment in loan.installments:
                update_installment_status(installment, as_of)
            refresh_loan_status(loan, today())
            refresh_client_risk(loan.client, today())
            changed = loan.status != previous
            db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception("daily_close_failed", extra={"context": {"loan_id": loan_id}})
            summary["failed_loans"].append(loan_id)
        else:
            summary["loans"] += 1
            summary["accrual_rows"] += created
            summary["status_changes"] += int(changed)

    logger.info("daily_close_finished", extra={"context": summary})
    return summary
