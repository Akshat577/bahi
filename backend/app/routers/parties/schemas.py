from datetime import date, datetime

from pydantic import BaseModel, Field, field_serializer

from app.shared.schemas import ORM, PartyType


class PartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    party_type: PartyType = "customer"
    phone: str | None = None
    email: str | None = None
    gstin: str | None = Field(default=None, max_length=15)
    address: str | None = None
    state: str | None = None
    opening_balance: float = 0


class PartyOut(PartyIn, ORM):
    id: int
    created_at: datetime
    last_reminded_at: datetime | None = None

    @field_serializer("last_reminded_at")
    def _utc(self, value: datetime | None) -> str | None:
        return value.replace(tzinfo=None).isoformat() + "Z" if value else None

    balance: float = 0


class LedgerEntry(BaseModel):
    date: date
    kind: str
    ref: str | None
    invoice_id: int | None = None
    debit: float = 0  # increases what the party owes us
    credit: float = 0  # decreases it
    balance: float


class LedgerOut(BaseModel):
    party: PartyOut
    entries: list[LedgerEntry]
    closing_balance: float
