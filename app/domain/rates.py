from decimal import Decimal

from app.domain.enums import RateType

ONE = Decimal(1)
HUNDRED = Decimal(100)
MONTHS_PER_YEAR = Decimal(12)
DAYS_PER_MONTH = Decimal(30)
LATE_FACTOR = Decimal("1.5")


def monthly_rate(rate_percent: Decimal, rate_type: RateType) -> Decimal:
    annual = rate_percent / HUNDRED
    if rate_type == RateType.NMV:
        return annual / MONTHS_PER_YEAR
    return (ONE + annual) ** (ONE / MONTHS_PER_YEAR) - ONE


def effective_annual_percent(rate_percent: Decimal, rate_type: RateType) -> Decimal:
    if rate_type == RateType.EA:
        return rate_percent
    return ((ONE + monthly_rate(rate_percent, rate_type)) ** 12 - ONE) * HUNDRED


def late_annual_percent(loan_ea_percent: Decimal, usury_percent: Decimal) -> Decimal:
    return min(loan_ea_percent * LATE_FACTOR, usury_percent)


def late_daily_rate(loan_ea_percent: Decimal, usury_percent: Decimal) -> Decimal:
    capped = late_annual_percent(loan_ea_percent, usury_percent)
    return monthly_rate(capped, RateType.EA) / DAYS_PER_MONTH
