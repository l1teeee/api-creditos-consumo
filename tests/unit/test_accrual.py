from datetime import date, timedelta
from decimal import Decimal

from app.domain.accrual import daily_interest, days_between, late_interest_by_day
from app.domain.enums import RateType
from app.domain.rates import effective_annual_percent

LOAN_EA = effective_annual_percent(Decimal("24"), RateType.NMV)
OVERDUE = Decimal("1646396.38")
LATE_DAYS = [(day, OVERDUE) for day in days_between(date(2026, 9, 2), date(2026, 9, 16))]


def usury(day):
    return Decimal("27.62")


def test_daily_interest_adds_up_to_the_installment_interest():
    start, due = date(2026, 3, 1), date(2026, 4, 1)
    days = days_between(start + timedelta(days=1), due)

    total = sum(daily_interest(Decimal("400000.00"), start, due, day) for day in days)

    assert len(days) == 31
    assert total == Decimal("400000.00")


def test_late_interest_for_fifteen_days_on_overdue_principal():
    rows = late_interest_by_day(LATE_DAYS, LOAN_EA, usury)

    assert sum(amount for _, amount in rows) == Decimal("16901.78")


def test_late_interest_does_not_depend_on_how_often_it_is_accrued():
    recorded = {}
    for cut in range(1, len(LATE_DAYS) + 1):
        for day, amount in late_interest_by_day(LATE_DAYS[:cut], LOAN_EA, usury, recorded):
            recorded[day] = amount

    assert sum(recorded.values()) == Decimal("16901.78")
