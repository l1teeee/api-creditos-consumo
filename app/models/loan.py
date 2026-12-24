from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import AmortizationType, InstallmentStatus, LoanStatus, RateType
from app.extensions import db


class Loan(db.Model):
    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("requested_amount > 0", name="requested_amount"),
        CheckConstraint("approved_amount > 0", name="approved_amount"),
        CheckConstraint("rate_percent >= 0", name="rate_percent"),
        CheckConstraint("insurance_rate_percent >= 0", name="insurance_rate_percent"),
        CheckConstraint("term_months BETWEEN 1 AND 360", name="term_months"),
        CheckConstraint("outstanding_principal >= 0", name="outstanding_principal"),
        Index("ix_loans_client_id", "client_id"),
        Index("ix_loans_status", "status"),
        {"comment": "Créditos de consumo"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    requested_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    approved_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    rate_type: Mapped[RateType] = mapped_column(Enum(RateType, name="rate_type"))
    rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), comment="Tasa anual en porcentaje, EA o NMV según rate_type"
    )
    term_months: Mapped[int] = mapped_column(SmallInteger)
    amortization_type: Mapped[AmortizationType] = mapped_column(
        Enum(AmortizationType, name="amortization_type")
    )
    insurance_rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), server_default="0", comment="Seguro de vida mensual sobre saldo, en porcentaje"
    )
    status: Mapped[LoanStatus] = mapped_column(
        Enum(LoanStatus, name="loan_status"), comment="Estado del ciclo de vida del crédito"
    )
    disbursement_date: Mapped[date] = mapped_column(Date)
    outstanding_principal: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), comment="Saldo de capital, se concilia contra los pagos aplicados y la contabilidad"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    client: Mapped["Client"] = relationship(back_populates="loans")
    installments: Mapped[list["Installment"]] = relationship(
        back_populates="loan", order_by="Installment.number", cascade="all, delete-orphan"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="loan", order_by="Payment.id"
    )
    legal_costs: Mapped[list["LegalCost"]] = relationship(order_by="LegalCost.id")


class Installment(db.Model):
    __tablename__ = "installments"
    __table_args__ = (
        UniqueConstraint("loan_id", "number", name="uq_installments_loan_number"),
        CheckConstraint("number > 0", name="number"),
        CheckConstraint(
            "principal >= 0 AND interest >= 0 AND insurance >= 0 AND other_charges >= 0",
            name="amounts",
        ),
        CheckConstraint("principal_paid BETWEEN 0 AND principal", name="principal_paid"),
        CheckConstraint("interest_paid BETWEEN 0 AND interest", name="interest_paid"),
        CheckConstraint("insurance_paid BETWEEN 0 AND insurance", name="insurance_paid"),
        CheckConstraint("other_paid BETWEEN 0 AND other_charges", name="other_paid"),
        CheckConstraint("late_interest_paid >= 0", name="late_interest_paid"),
        Index("ix_installments_due_pending", "due_date", postgresql_where=text("status <> 'PAGADA'")),
        {"comment": "Plan de pagos (tabla de amortización)"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"))
    number: Mapped[int] = mapped_column(SmallInteger)
    due_date: Mapped[date] = mapped_column(Date)
    principal: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    interest: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    insurance: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    other_charges: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    total: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), Computed("principal + interest + insurance + other_charges", persisted=True)
    )
    closing_balance: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), comment="Saldo de capital después de pagar la cuota"
    )
    principal_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    interest_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    insurance_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    other_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    late_interest_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    status: Mapped[InstallmentStatus] = mapped_column(
        Enum(InstallmentStatus, name="installment_status"), server_default="PENDIENTE"
    )
    paid_on: Mapped[date | None] = mapped_column(Date)

    loan: Mapped[Loan] = relationship(back_populates="installments")
    accruals: Mapped[list["InterestAccrual"]] = relationship(
        back_populates="installment", order_by="InterestAccrual.accrual_date", cascade="all, delete-orphan"
    )
    allocations: Mapped[list["PaymentAllocation"]] = relationship(
        back_populates="installment"
    )


class LegalCost(db.Model):
    __tablename__ = "legal_costs"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("amount_paid BETWEEN 0 AND amount", name="amount_paid"),
        Index("ix_legal_costs_loan_id", "loan_id"),
        {"comment": "Costas judiciales cargadas al crédito"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"))
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    incurred_on: Mapped[date] = mapped_column(Date)
