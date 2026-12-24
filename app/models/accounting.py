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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import AccountNature, AccrualKind, EntryType
from app.extensions import db


class Account(db.Model):
    __tablename__ = "accounts"
    __table_args__ = {"comment": "Cuentas PUC usadas por el sistema"}

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    nature: Mapped[AccountNature] = mapped_column(Enum(AccountNature, name="account_nature"))


class JournalEntry(db.Model):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("reverses_entry_id", name="uq_journal_entries_reverses_entry_id"),
        Index("ix_journal_entries_loan_id", "loan_id"),
        Index("ix_journal_entries_payment_id", "payment_id"),
        {"comment": "Comprobantes contables, no se editan ni se borran, se reversan"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"))
    entry_type: Mapped[EntryType] = mapped_column(Enum(EntryType, name="entry_type"))
    entry_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(200))
    reverses_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_entries.id"), comment="Comprobante que este reverso anula"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="entry", order_by="JournalLine.id", cascade="all, delete-orphan"
    )
    payment: Mapped["Payment | None"] = relationship()
    reverses: Mapped["JournalEntry | None"] = relationship(remote_side="JournalEntry.id")


class JournalLine(db.Model):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0 AND (debit > 0) <> (credit > 0)", name="one_side"),
        Index("ix_journal_lines_entry_id", "entry_id"),
        Index("ix_journal_lines_account_code", "account_code"),
        {"comment": "Movimientos de partida doble"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"))
    account_code: Mapped[str] = mapped_column(ForeignKey("accounts.code"))
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default="0")

    entry: Mapped[JournalEntry] = relationship(back_populates="lines")


class InterestAccrual(db.Model):
    __tablename__ = "interest_accruals"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount"),
        Index(
            "uq_interest_accruals_day",
            "installment_id",
            "accrual_date",
            "kind",
            unique=True,
            postgresql_where=text("kind <> 'CORRIENTE_ANTICIPADA'"),
        ),
        Index("ix_interest_accruals_installment_id", "installment_id"),
        {"comment": "Causación diaria de interés corriente y de mora"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    installment_id: Mapped[int] = mapped_column(ForeignKey("installments.id"))
    accrual_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[AccrualKind] = mapped_column(Enum(AccrualKind, name="accrual_kind"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"))

    installment: Mapped["Installment"] = relationship(back_populates="accruals")
    journal_entry: Mapped[JournalEntry] = relationship()
