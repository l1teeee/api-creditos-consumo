from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Decimal

from app.domain.money import ZERO, money
from app.domain.rates import late_daily_rate


def days_between(start: date, end: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def interest_earned_up_to(interest: Decimal, period_start: date, due_date: date, day: date) -> Decimal:
    total_days = (due_date - period_start).days
    elapsed = min(max((day - period_start).days, 0), total_days)
    return money(interest * elapsed / total_days)


def daily_interest(interest: Decimal, period_start: date, due_date: date, day: date) -> Decimal:
    previous = day - timedelta(days=1)
    return interest_earned_up_to(interest, period_start, due_date, day) - interest_earned_up_to(
        interest, period_start, due_date, previous
    )


def late_interest_by_day(
    balances: Iterable[tuple[date, Decimal]],
    loan_ea_percent: Decimal,
    usury_for: Callable[[date], Decimal],
    recorded: dict[date, Decimal] | None = None,
) -> list[tuple[date, Decimal]]:
    recorded = recorded or {}
    accumulated = Decimal(0)
    posted = ZERO
    rows = []
    for day, overdue_principal in balances:
        accumulated += overdue_principal * late_daily_rate(loan_ea_percent, usury_for(day))
        if day in recorded:
            posted += recorded[day]
            continue
        amount = money(accumulated) - posted
        if amount > 0:
            rows.append((day, amount))
            posted += amount
    return rows
