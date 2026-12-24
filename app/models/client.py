from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Identity,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import DocumentType, RiskCategory
from app.extensions import db


class Client(db.Model):
    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("document_type", "document_number", name="uq_clients_document"),
        CheckConstraint("credit_score BETWEEN 150 AND 950", name="credit_score"),
        CheckConstraint("monthly_income >= 0", name="monthly_income"),
        CheckConstraint("monthly_obligations >= 0", name="monthly_obligations"),
        {"comment": "Clientes y datos para evaluar su capacidad de pago"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_type: Mapped[DocumentType] = mapped_column(
        Enum(DocumentType, name="document_type"), comment="CC, CE, NIT o pasaporte"
    )
    document_number: Mapped[str] = mapped_column(String(20))
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    birth_date: Mapped[date | None] = mapped_column(Date)
    email: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))
    city: Mapped[str] = mapped_column(String(80))
    credit_score: Mapped[int] = mapped_column(
        SmallInteger, comment="Puntaje de la central de riesgo (150 a 950)"
    )
    risk_category: Mapped[RiskCategory] = mapped_column(
        Enum(RiskCategory, name="risk_category"),
        server_default="A",
        comment="Calificación de cartera (A a E) según días de mora",
    )
    monthly_income: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    monthly_obligations: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), server_default="0", comment="Cuotas declaradas en otras entidades"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    loans: Mapped[list["Loan"]] = relationship(back_populates="client")
