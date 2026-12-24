from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.enums import AmortizationType
from app.domain.money import money


@dataclass(frozen=True)
class ScheduleRow:
    number: int
    due_date: date
    principal: Decimal
    interest: Decimal
    insurance: Decimal
    balance: Decimal

    @property
    def total(self) -> Decimal:
        return self.principal + self.interest + self.insurance


def add_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def monthly_due_dates(start: date, term_months: int) -> list[date]:
    return [add_months(start, number) for number in range(1, term_months + 1)]


def fixed_installment(principal: Decimal, rate: Decimal, periods: int) -> Decimal:
    if rate == 0:
        return money(principal / periods)
    factor = (1 + rate) ** periods
    return money(principal * rate * factor / (factor - 1))


def build_schedule(
    principal: Decimal,
    rate: Decimal,
    due_dates: list[date],
    amortization_type: AmortizationType,
    insurance_rate: Decimal = Decimal(0),
    first_number: int = 1,
) -> list[ScheduleRow]:
    balance = money(principal)
    periods = len(due_dates)
    installment = fixed_installment(balance, rate, periods)
    constant_principal = money(balance / periods)
    rows = []

    for offset, due_date in enumerate(due_dates):
        interest = money(balance * rate)
        if offset == periods - 1:
            capital = balance
        elif amortization_type == AmortizationType.CUOTA_FIJA:
            capital = installment - interest
        else:
            capital = constant_principal
        capital = max(min(capital, balance), Decimal(0))
        insurance = money(balance * insurance_rate)
        balance -= capital
        rows.append(ScheduleRow(first_number + offset, due_date, capital, interest, insurance, balance))

    return rows
