import itertools
import os
from datetime import date
from decimal import Decimal

import pytest
from dotenv import load_dotenv
from flask_migrate import upgrade
from sqlalchemy import create_engine, make_url, text

from app import create_app
from app.domain.enums import DocumentType
from app.extensions import db
from app.models import Client, UsuryRate

load_dotenv()

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://credits:credits@localhost:5433/credits_test"
)
TRUNCATE_ALL = (
    "TRUNCATE clients, usury_rates, loans, installments, legal_costs, payments, payment_allocations, "
    "journal_entries, journal_lines, interest_accruals, audit_log RESTART IDENTITY CASCADE"
)


def create_database(url) -> None:
    if not url.database.endswith("_test"):
        raise RuntimeError("Test databases must have a name ending in _test")
    engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        query = text("SELECT 1 FROM pg_database WHERE datname = :name")
        if not connection.scalar(query, {"name": url.database}):
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_app():
    create_database(make_url(TEST_DATABASE_URL))
    app = create_app(
        {"SQLALCHEMY_DATABASE_URI": TEST_DATABASE_URL, "TESTING": True, "LOG_LEVEL": "CRITICAL"}
    )
    with app.app_context():
        db.session.execute(text("DROP SCHEMA public CASCADE"))
        db.session.execute(text("CREATE SCHEMA public"))
        db.session.commit()
        upgrade()
    return app


@pytest.fixture
def app(migrated_app):
    migrated_app.config["TODAY"] = date(2026, 3, 1)
    with migrated_app.app_context():
        db.session.execute(text(TRUNCATE_ALL))
        db.session.add(
            UsuryRate(
                valid_from=date(2026, 1, 1),
                valid_to=date(2026, 12, 31),
                rate_percent=Decimal("27.62"),
                source="tests",
            )
        )
        db.session.commit()
    return migrated_app


@pytest.fixture
def http(app):
    return app.test_client()


@pytest.fixture
def set_today(app):
    def setter(day: str) -> None:
        app.config["TODAY"] = date.fromisoformat(day)

    return setter


@pytest.fixture
def make_client(app):
    numbers = itertools.count(1)

    def factory(score: int = 780, income: str = "9000000", obligations: str = "0") -> int:
        with app.app_context():
            client = Client(
                document_type=DocumentType.CC,
                document_number=f"{next(numbers):010d}",
                first_name="Ana",
                last_name="Prueba",
                city="Bogotá",
                credit_score=score,
                monthly_income=Decimal(income),
                monthly_obligations=Decimal(obligations),
            )
            db.session.add(client)
            db.session.commit()
            return client.id

    return factory


@pytest.fixture
def loan_payload(make_client):
    def factory(**overrides) -> dict:
        payload = {
            "amount": "20000000",
            "rate_percent": "24",
            "rate_type": "NMV",
            "term_months": 12,
            "amortization_type": "CUOTA_FIJA",
            "disbursement_date": "2026-03-01",
        }
        payload.update(overrides)
        payload.setdefault("client_id", make_client())
        return payload

    return factory


@pytest.fixture
def create_loan(http, loan_payload):
    def factory(**overrides) -> dict:
        response = http.post("/api/v1/loans", json=loan_payload(**overrides))
        assert response.status_code == 201, response.get_json()
        return response.get_json()

    return factory


@pytest.fixture
def pay(http, set_today):
    def factory(loan_id: int, amount: str, reference: str, day: str, expected: int = 201) -> dict:
        set_today(day)
        payload = {"amount": amount, "reference": reference, "method": "PSE", "payment_date": day}
        response = http.post(f"/api/v1/loans/{loan_id}/payments", json=payload)
        assert response.status_code == expected, response.get_json()
        return response.get_json()

    return factory


@pytest.fixture
def query(app):
    def runner(sql: str, **params) -> list:
        with app.app_context():
            return db.session.execute(text(sql), params).all()

    return runner


@pytest.fixture
def account_balance(query):
    def runner(account: str, loan_id: int) -> Decimal:
        rows = query(
            "SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM journal_lines l "
            "JOIN journal_entries e ON e.id = l.entry_id "
            "WHERE e.loan_id = :loan AND l.account_code = :account",
            loan=loan_id,
            account=account,
        )
        return rows[0][0]

    return runner
