from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.domain.enums import DocumentType
from app.extensions import db
from app.models import Client, UsuryRate

CLIENTS = [
    {
        "document_type": DocumentType.CC,
        "document_number": "1000000001",
        "first_name": "Laura",
        "last_name": "Gómez",
        "city": "Bogotá",
        "credit_score": 780,
        "monthly_income": Decimal("9000000"),
        "monthly_obligations": Decimal("500000"),
    },
    {
        "document_type": DocumentType.CC,
        "document_number": "1000000002",
        "first_name": "Andrés",
        "last_name": "Ríos",
        "city": "Medellín",
        "credit_score": 560,
        "monthly_income": Decimal("4000000"),
        "monthly_obligations": Decimal("0"),
    },
    {
        "document_type": DocumentType.CE,
        "document_number": "2000000003",
        "first_name": "María",
        "last_name": "Pérez",
        "city": "Cali",
        "credit_score": 700,
        "monthly_income": Decimal("2500000"),
        "monthly_obligations": Decimal("0"),
    },
]

USURY_RATES = [
    (date(2026, 3, 1), date(2026, 10, 31), "27.62", "Supuesto del ejercicio de la prueba"),
    (date(2026, 11, 1), date(2026, 11, 30), "28.34", "Superfinanciera, consumo y ordinario"),
    (date(2026, 12, 1), date(2026, 12, 31), "29.27", "Superfinanciera, consumo y ordinario"),
]


def seed_data() -> dict:
    created = {"clients": 0, "usury_rates": 0}

    for data in CLIENTS:
        exists = db.session.scalar(
            select(Client.id).where(
                Client.document_type == data["document_type"],
                Client.document_number == data["document_number"],
            )
        )
        if not exists:
            db.session.add(Client(**data))
            created["clients"] += 1

    for valid_from, valid_to, rate, source in USURY_RATES:
        overlaps = db.session.scalar(
            select(UsuryRate.id).where(UsuryRate.valid_from <= valid_to, UsuryRate.valid_to >= valid_from)
        )
        if not overlaps:
            db.session.add(
                UsuryRate(valid_from=valid_from, valid_to=valid_to, rate_percent=Decimal(rate), source=source)
            )
            created["usury_rates"] += 1

    db.session.commit()
    return created
