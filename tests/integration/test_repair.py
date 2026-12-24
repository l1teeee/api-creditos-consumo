from decimal import Decimal

import pytest
from sqlalchemy import text

from app.extensions import db
from app.services.reconciliation import reconcile
from app.services.repair import repair

UNIQUE_INDEX = (
    "CREATE UNIQUE INDEX uq_payments_method_reference ON payments (method, reference) "
    "WHERE status = 'APLICADO'"
)


def execute(app, *statements):
    with app.app_context():
        for statement in statements:
            db.session.execute(text(statement))
        db.session.commit()


@pytest.fixture
def corrupted_loan(app, create_loan, pay, set_today, monkeypatch):
    loan_id = create_loan()["id"]
    execute(app, "DROP INDEX uq_payments_method_reference")
    monkeypatch.setattr("app.services.payments.find_applied", lambda method, reference: None)
    pay(loan_id, "1891191.93", "PSE-DUP", "2026-04-01")
    pay(loan_id, "1891191.93", "PSE-DUP", "2026-04-01")
    execute(
        app,
        "ALTER TABLE journal_lines DISABLE TRIGGER trg_journal_lines_balance",
        "INSERT INTO journal_lines (entry_id, account_code, debit) "
        "SELECT id, '137010', 100000 FROM journal_entries WHERE entry_type = 'DESEMBOLSO'",
        "ALTER TABLE journal_lines ENABLE TRIGGER trg_journal_lines_balance",
    )
    set_today("2026-07-15")
    yield loan_id
    execute(app, "TRUNCATE payments RESTART IDENTITY CASCADE", UNIQUE_INDEX)


def findings(app):
    with app.app_context():
        return {check for check, rows in reconcile().items() if rows}


def run_repair(app, dry_run=False):
    with app.app_context():
        today = app.config["TODAY"]
        return repair(today.replace(day=14), today, dry_run=dry_run)


def test_reconciliation_detects_the_four_symptoms(app, corrupted_loan):
    assert findings(app) >= {
        "duplicate_payments",
        "unbalanced_entries",
        "overdue_marked_current",
        "missing_accrual_days",
        "missing_late_interest",
        "portfolio_vs_ledger",
    }


def test_dry_run_reports_without_changing_anything(app, corrupted_loan, query):
    before = findings(app)

    report = run_repair(app, dry_run=True)

    assert report["annulled_payments"] == [2]
    assert report["manual_review"] == []
    assert findings(app) == before
    assert query("SELECT COUNT(*) FROM audit_log")[0][0] == 0


def test_repair_leaves_the_books_consistent_and_audited(app, corrupted_loan, query, account_balance):
    report = run_repair(app)

    assert report["manual_review"] == []
    assert report["annulled_payments"] == [2]
    assert report["regenerated_entries"] == [1]
    assert report["reversed_accruals"] == 1
    assert report["accrual_rows"] > 0
    assert findings(app) == set()

    loan = query("SELECT status::text, outstanding_principal FROM loans")[0]
    assert tuple(loan) == ("EN_MORA", Decimal("18508808.07"))
    assert account_balance("137010", corrupted_loan) == Decimal("18508808.07")
    assert account_balance("111005", corrupted_loan) == Decimal("-18108808.07")

    actions = {row[0] for row in query("SELECT DISTINCT action FROM audit_log")}
    assert {
        "ANNUL_DUPLICATE_PAYMENT",
        "REBUILD_INSTALLMENT",
        "REBUILD_BALANCE",
        "REGENERATE_ENTRY",
        "REVERSE_EARLY_ACCRUAL",
        "ACCRUE_MISSING_DAYS",
        "CHANGE_LOAN_STATUS",
    } <= actions

    audit_rows = query("SELECT COUNT(*) FROM audit_log")[0][0]
    second = run_repair(app)

    changes = ("annulled_payments", "rebuilt_loans", "regenerated_entries", "status_changes", "manual_review")
    assert all(second[key] == [] for key in changes)
    assert second["accrual_rows"] == 0
    assert second["reversed_accruals"] == 0
    assert query("SELECT COUNT(*) FROM audit_log")[0][0] == audit_rows
    assert findings(app) == set()


def test_accounting_records_cannot_be_edited(app, create_loan):
    create_loan()

    with pytest.raises(Exception, match="post a reversal instead"):
        execute(app, "UPDATE journal_lines SET debit = 1 WHERE id = 1")
    with pytest.raises(Exception, match="is unbalanced"):
        execute(app, "INSERT INTO journal_lines (entry_id, account_code, debit) VALUES (1, '111005', 1)")


def test_reconciliation_compares_interest_receivable_with_the_ledger(app, create_loan, set_today):
    create_loan()
    set_today("2026-05-15")
    app.test_cli_runner().invoke(args=["accrue"])
    assert findings(app) == set()

    execute(app, "DELETE FROM interest_accruals WHERE kind = 'MORA' AND accrual_date > '2026-04-20'")

    assert findings(app) == {"interest_vs_ledger", "missing_late_interest"}


def test_reconciliation_detects_altered_insurance(app, create_loan, pay):
    loan_id = create_loan(insurance_rate_percent="0.05")["id"]
    pay(loan_id, "1901191.93", "PSE-1", "2026-04-01")

    execute(app, "UPDATE installments SET insurance_paid = 0 WHERE number = 1")

    assert findings(app) == {"installments_vs_allocations"}
