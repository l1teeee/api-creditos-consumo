from decimal import Decimal

from app.domain.allocation import Due, allocate
from app.domain.enums import Concept

DUES = [
    Due(Concept.CAPITAL, Decimal("800000"), order=1),
    Due(Concept.CORRIENTE, Decimal("200000"), order=1),
    Due(Concept.MORA, Decimal("15000"), order=1),
    Due(Concept.SEGURO, Decimal("10000"), order=1),
    Due(Concept.COSTAS, Decimal("50000"), order=1),
]


def test_payment_follows_the_legal_order():
    applied, remaining = allocate(Decimal("1100000"), DUES)

    assert [item.concept for item in applied] == [
        Concept.COSTAS,
        Concept.SEGURO,
        Concept.MORA,
        Concept.CORRIENTE,
        Concept.CAPITAL,
    ]
    assert remaining == Decimal("25000")


def test_partial_payment_stops_where_the_money_ends():
    applied, remaining = allocate(Decimal("70000"), DUES)

    assert [(item.concept, item.amount) for item in applied] == [
        (Concept.COSTAS, Decimal("50000")),
        (Concept.SEGURO, Decimal("10000")),
        (Concept.MORA, Decimal("10000")),
    ]
    assert remaining == 0


def test_older_installments_are_paid_first_within_a_concept():
    dues = [
        Due(Concept.CORRIENTE, Decimal("100"), order=2, target="second"),
        Due(Concept.CORRIENTE, Decimal("100"), order=1, target="first"),
    ]

    applied, _ = allocate(Decimal("150"), dues)

    assert [(item.target, item.amount) for item in applied] == [("first", 100), ("second", 50)]
