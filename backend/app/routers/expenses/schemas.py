from datetime import date

from pydantic import BaseModel, Field

from app.shared.schemas import ORM, PaymentMode


class ExpenseIn(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    date: date
    amount: float = Field(gt=0)
    mode: PaymentMode = "cash"
    account_id: int | None = None  # paid from; defaults by mode
    notes: str | None = None


class ExpenseOut(ExpenseIn, ORM):
    id: int
    account_name: str | None
