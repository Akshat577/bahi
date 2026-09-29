from datetime import date

from pydantic import BaseModel, Field

from app.shared.schemas import ORM


class JournalLineIn(BaseModel):
    account_id: int
    party_id: int | None = None
    debit: float = Field(default=0, ge=0)
    credit: float = Field(default=0, ge=0)


class JournalIn(BaseModel):
    date: date
    narration: str | None = None
    lines: list[JournalLineIn] = Field(min_length=2)


class JournalLineOut(ORM):
    id: int
    account_id: int
    account_name: str
    party_id: int | None
    party_name: str | None
    debit: float
    credit: float


class JournalOut(ORM):
    id: int
    number: str
    date: date
    narration: str | None
    total: float
    lines: list[JournalLineOut]
