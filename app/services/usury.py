import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.errors import BusinessRuleError
from app.extensions import db
from app.models import UsuryRate

logger = logging.getLogger(__name__)


class UsuryTable:
    def __init__(self, rates: list[UsuryRate]) -> None:
        self.rates = sorted(rates, key=lambda rate: rate.valid_from)
        self._warned = False

    @classmethod
    def load(cls) -> "UsuryTable":
        return cls(list(db.session.scalars(select(UsuryRate))))

    def percent_on(self, day: date, strict: bool = False) -> Decimal:
        current = None
        for rate in self.rates:
            if rate.valid_from > day:
                break
            current = rate

        if current is None or (strict and current.valid_to < day):
            raise BusinessRuleError(
                f"No usury rate is registered for {day.isoformat()}", code="usury_rate_unavailable"
            )
        if current.valid_to < day and not self._warned:
            logger.warning("usury_rate_expired", extra={"context": {"date": day, "last": current.valid_to}})
            self._warned = True
        return current.rate_percent
