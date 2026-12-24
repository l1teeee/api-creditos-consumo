from datetime import date
from decimal import Decimal

from app.domain.amortization import add_months, build_schedule, monthly_due_dates
from app.domain.enums import AmortizationType

AMOUNT = Decimal("20000000")
RATE = Decimal("0.02")
DUE_DATES = monthly_due_dates(date(2026, 3, 1), 12)


def test_fixed_installment_schedule_of_the_exercise():
    rows = build_schedule(AMOUNT, RATE, DUE_DATES, AmortizationType.CUOTA_FIJA)

    assert {row.total for row in rows[:-1]} == {Decimal("1891191.93")}
    assert rows[-1].total == Decimal("1891191.98")
    assert sum(row.interest for row in rows) == Decimal("2694303.21")
    assert sum(row.principal for row in rows) == AMOUNT
    assert rows[-1].balance == 0
    assert (rows[5].principal, rows[5].interest, rows[5].balance) == (
        Decimal("1646396.38"),
        Decimal("244795.55"),
        Decimal("10593380.93"),
    )


def test_constant_principal_schedule():
    rows = build_schedule(AMOUNT, RATE, DUE_DATES, AmortizationType.ABONO_CONSTANTE)

    assert {row.principal for row in rows[:-1]} == {Decimal("1666666.67")}
    assert rows[-1].principal == Decimal("1666666.63")
    assert rows[0].total == Decimal("2066666.67")
    assert [row.interest for row in rows] == sorted((row.interest for row in rows), reverse=True)


def test_life_insurance_is_charged_on_the_opening_balance():
    rows = build_schedule(AMOUNT, RATE, DUE_DATES, AmortizationType.CUOTA_FIJA, Decimal("0.0005"))

    assert rows[0].insurance == Decimal("10000.00")
    assert rows[1].insurance == Decimal("9254.40")


def test_due_dates_are_clipped_to_the_end_of_short_months():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)
    assert add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
