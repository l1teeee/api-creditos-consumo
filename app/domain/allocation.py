from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.domain.enums import Concept

PRIORITY = [
    Concept.COSTAS,
    Concept.SEGURO,
    Concept.OTROS,
    Concept.MORA,
    Concept.CORRIENTE,
    Concept.CAPITAL,
]


@dataclass(frozen=True)
class Due:
    concept: Concept
    amount: Decimal
    order: int = 0
    target: Any = None


@dataclass(frozen=True)
class Applied:
    concept: Concept
    amount: Decimal
    target: Any = None


def allocate(amount: Decimal, dues: list[Due]) -> tuple[list[Applied], Decimal]:
    remaining = amount
    applied = []
    for due in sorted(dues, key=lambda item: (PRIORITY.index(item.concept), item.order)):
        portion = min(remaining, due.amount)
        if portion > 0:
            applied.append(Applied(due.concept, portion, due.target))
            remaining -= portion
    return applied, remaining
