from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.domain.enums import AccrualKind, Concept, EntryType
from app.domain.money import ZERO
from app.extensions import db
from app.models import JournalEntry, JournalLine, LegalCost, Loan, Payment

BANKS = "111005"
LOAN_PORTFOLIO = "137010"
INTEREST_RECEIVABLE = "13451001"
LATE_INTEREST_RECEIVABLE = "13451002"
LEGAL_COSTS_RECEIVABLE = "138095"
INSURANCE_PAYABLE = "281505"
INTEREST_INCOME = "41502001"
LATE_INTEREST_INCOME = "41502002"
OTHER_INCOME = "429505"

CONCEPT_ACCOUNTS = {
    Concept.COSTAS: LEGAL_COSTS_RECEIVABLE,
    Concept.SEGURO: INSURANCE_PAYABLE,
    Concept.OTROS: OTHER_INCOME,
    Concept.MORA: LATE_INTEREST_RECEIVABLE,
    Concept.CORRIENTE: INTEREST_RECEIVABLE,
    Concept.CAPITAL: LOAN_PORTFOLIO,
    Concept.ABONO_CAPITAL: LOAN_PORTFOLIO,
}


def debit(account: str, amount: Decimal) -> JournalLine:
    return JournalLine(account_code=account, debit=amount, credit=ZERO)


def credit(account: str, amount: Decimal) -> JournalLine:
    return JournalLine(account_code=account, debit=ZERO, credit=amount)


def post(
    loan: Loan,
    entry_type: EntryType,
    day: date,
    description: str,
    lines: list[JournalLine],
    payment: Payment | None = None,
    reverses: JournalEntry | None = None,
) -> JournalEntry:
    entry = JournalEntry(
        loan_id=loan.id,
        entry_type=entry_type,
        entry_date=day,
        description=description,
        lines=lines,
        payment=payment,
        reverses=reverses,
    )
    db.session.add(entry)
    return entry


def disbursement_entry(loan: Loan, day: date) -> JournalEntry:
    lines = [debit(LOAN_PORTFOLIO, loan.approved_amount), credit(BANKS, loan.approved_amount)]
    return post(loan, EntryType.DESEMBOLSO, day, f"Desembolso crédito {loan.id}", lines)


def accrual_entry(loan: Loan, day: date, kind: AccrualKind, amount: Decimal) -> JournalEntry:
    if kind == AccrualKind.MORA:
        receivable, income = LATE_INTEREST_RECEIVABLE, LATE_INTEREST_INCOME
        label = "interés de mora"
    else:
        receivable, income = INTEREST_RECEIVABLE, INTEREST_INCOME
        label = "interés corriente"
    lines = [debit(receivable, amount), credit(income, amount)]
    return post(loan, EntryType.CAUSACION, day, f"Causación {label} crédito {loan.id}", lines)


def collection_entry(loan: Loan, payment: Payment, day: date) -> JournalEntry:
    totals: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    for allocation in payment.allocations:
        totals[CONCEPT_ACCOUNTS[allocation.concept]] += allocation.amount
    lines = [debit(BANKS, payment.amount)]
    lines += [credit(account, amount) for account, amount in totals.items()]
    description = f"Recaudo {payment.method.value} ref {payment.reference}"
    return post(loan, EntryType.RECAUDO, day, description, lines, payment=payment)


def legal_cost_entry(loan: Loan, cost: LegalCost) -> JournalEntry:
    lines = [debit(LEGAL_COSTS_RECEIVABLE, cost.amount), credit(BANKS, cost.amount)]
    return post(loan, EntryType.COSTAS, cost.incurred_on, f"Costas judiciales crédito {loan.id}", lines)


def reversal_entry(loan: Loan, original: JournalEntry, day: date, reason: str) -> JournalEntry:
    lines = [
        JournalLine(account_code=line.account_code, debit=line.credit, credit=line.debit)
        for line in original.lines
    ]
    return post(loan, EntryType.REVERSO, day, reason, lines, payment=original.payment, reverses=original)
