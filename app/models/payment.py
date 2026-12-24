from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import Concept, PaymentMethod, PaymentStatus
from app.extensions import db


class Payment(db.Model):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        Index(
            "uq_payments_method_reference",
            "method",
            "reference",
            unique=True,
            postgresql_where=text("status = 'APLICADO'"),
        ),
        Index("ix_payments_loan_date", "loan_id", "payment_date"),
        {"comment": "Pagos recibidos, method + reference garantiza idempotencia"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"))
    payment_date: Mapped[date] = mapped_column(Date)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    reference: Mapped[str] = mapped_column(String(80), comment="Referencia de la pasarela o del banco")
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, name="payment_method"))
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"),
        server_default="APLICADO",
        comment="ANULADO cuando se corrige un pago duplicado",
    )

    loan: Mapped["Loan"] = relationship(back_populates="payments")
    allocations: Mapped[list["PaymentAllocation"]] = relationship(
        back_populates="payment", order_by="PaymentAllocation.id", cascade="all, delete-orphan"
    )


class PaymentAllocation(db.Model):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint(
            "(concept = 'COSTAS' AND legal_cost_id IS NOT NULL AND installment_id IS NULL) OR "
            "(concept = 'ABONO_CAPITAL' AND legal_cost_id IS NULL AND installment_id IS NULL) OR "
            "(concept NOT IN ('COSTAS', 'ABONO_CAPITAL') AND installment_id IS NOT NULL "
            "AND legal_cost_id IS NULL)",
            name="target",
        ),
        Index("ix_payment_allocations_payment_id", "payment_id"),
        Index("ix_payment_allocations_installment_id", "installment_id"),
        {"comment": "Porción de cada pago aplicada a cada concepto"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"))
    installment_id: Mapped[int | None] = mapped_column(ForeignKey("installments.id"))
    legal_cost_id: Mapped[int | None] = mapped_column(ForeignKey("legal_costs.id"))
    concept: Mapped[Concept] = mapped_column(Enum(Concept, name="allocation_concept"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))

    payment: Mapped[Payment] = relationship(back_populates="allocations")
    installment: Mapped["Installment | None"] = relationship(back_populates="allocations")
    legal_cost: Mapped["LegalCost | None"] = relationship()
