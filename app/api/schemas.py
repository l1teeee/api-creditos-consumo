from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.domain.enums import AmortizationType, PaymentMethod, RateType

Money = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]
BusinessDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]
Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")
]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoanTerms(RequestModel):
    amount: Money
    rate_percent: Decimal = Field(ge=0, le=200, max_digits=9, decimal_places=6)
    rate_type: RateType
    term_months: int = Field(ge=1, le=360)
    amortization_type: AmortizationType
    insurance_rate_percent: Decimal = Field(default=Decimal(0), ge=0, le=5, max_digits=7, decimal_places=6)


class SimulationRequest(LoanTerms):
    start_date: BusinessDate | None = None


class LoanRequest(LoanTerms):
    client_id: int = Field(gt=0, le=2**63 - 1)
    disbursement_date: BusinessDate | None = None


class PaymentRequest(RequestModel):
    amount: Money
    reference: Reference
    method: PaymentMethod
    payment_date: BusinessDate | None = None


class StatementQuery(RequestModel):
    as_of: BusinessDate | None = None
