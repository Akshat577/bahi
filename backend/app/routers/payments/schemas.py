from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.shared.schemas import ORM, PaymentMode


class PaymentIn(BaseModel):
    direction: Literal["in", "out"]
    party_id: int | None = None
    invoice_id: int | None = None
    date: date
    amount: float = Field(gt=0)
    mode: PaymentMode = "cash"
    account_id: int | None = None  # cash/bank account; defaults by mode
    reference: str | None = None
    notes: str | None = None


class PaymentOut(ORM):
    id: int
    direction: str
    party_id: int | None
    party_name: str
    invoice_id: int | None
    invoice_number: str | None
    date: date
    amount: float
    mode: str
    account_id: int | None
    account_name: str | None
    reference: str | None
    notes: str | None
