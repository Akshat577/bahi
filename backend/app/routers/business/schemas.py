from datetime import date

from pydantic import BaseModel, Field

from app.shared.schemas import ORM


class BusinessIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    gstin: str | None = Field(default=None, max_length=15)
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    state: str | None = None
    sale_prefix: str = "INV-"
    estimate_prefix: str = "EST-"
    purchase_prefix: str = "PUR-"
    credit_note_prefix: str = "CN-"
    debit_note_prefix: str = "DN-"
    bank_details: str | None = None
    terms: str | None = None


class BusinessOut(BusinessIn, ORM):
    id: int
    next_sale_no: int
    next_estimate_no: int
    next_purchase_no: int
    next_credit_note_no: int
    next_debit_note_no: int
    lock_date: date | None = None


class BusinessRef(BaseModel):
    id: int
    name: str
    role: str
