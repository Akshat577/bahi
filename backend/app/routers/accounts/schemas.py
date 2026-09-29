from typing import Literal

from pydantic import BaseModel, Field

from app.shared.schemas import ORM, AccountType


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: AccountType
    subtype: Literal["cash", "bank"] | None = None  # only for asset accounts
    opening_balance: float = 0  # debit-positive
    details: str | None = None


class AccountOut(ORM):
    id: int
    name: str
    type: str
    subtype: str | None
    system_key: str | None
    is_system: bool
    opening_balance: float
    details: str | None
    balance: float = 0  # debit-positive, today
