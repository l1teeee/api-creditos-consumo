from decimal import Decimal

from app.domain.enums import RateType
from app.domain.rates import effective_annual_percent, late_annual_percent, monthly_rate


def test_nominal_month_vencido_to_effective_annual():
    assert monthly_rate(Decimal("24"), RateType.NMV) == Decimal("0.02")
    effective = effective_annual_percent(Decimal("24"), RateType.NMV)
    assert effective.quantize(Decimal("0.000001")) == Decimal("26.824179")


def test_effective_annual_to_monthly_is_the_inverse_conversion():
    effective = effective_annual_percent(Decimal("24"), RateType.NMV)
    assert abs(monthly_rate(effective, RateType.EA) - Decimal("0.02")) < Decimal("1e-20")


def test_late_rate_is_one_and_a_half_times_but_never_above_usury():
    assert late_annual_percent(Decimal("10"), Decimal("27.62")) == Decimal("15")
    assert late_annual_percent(Decimal("26.824179"), Decimal("27.62")) == Decimal("27.62")
