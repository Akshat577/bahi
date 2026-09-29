from datetime import date, datetime

from pydantic import BaseModel, Field

from app.routers.payments.schemas import PaymentOut
from app.shared.schemas import ORM, InvoiceType, PaymentMode


class LineIn(BaseModel):
    item_id: int | None = None
    name: str = Field(min_length=1, max_length=200)
    hsn: str | None = None
    qty: float = Field(gt=0)
    unit: str | None = None
    rate: float = Field(ge=0)
    discount_pct: float = Field(default=0, ge=0, le=100)
    tax_rate: float = Field(default=0, ge=0, le=100)


class LineOut(ORM):
    id: int
    item_id: int | None
    name: str
    hsn: str | None
    qty: float
    unit: str | None
    rate: float
    discount_pct: float
    tax_rate: float
    taxable: float
    tax_amount: float
    amount: float


class InvoiceUpdate(BaseModel):
    number: str | None = None
    date: date
    due_date: date | None = None
    party_id: int | None = None
    place_of_supply: str | None = None
    notes: str | None = None
    against_invoice_id: int | None = None  # credit/debit notes only
    lines: list[LineIn] = Field(min_length=1)


class InvoiceIn(InvoiceUpdate):
    type: InvoiceType
    amount_received: float = Field(default=0, ge=0)
    payment_mode: PaymentMode = "cash"
    payment_account_id: int | None = None  # cash/bank account for amount_received; defaults by mode


class InvoiceSummary(ORM):
    id: int
    type: str
    number: str
    date: date
    due_date: date | None
    party_id: int | None
    party_name: str
    total: float
    amount_paid: float
    balance_due: float
    status: str
    converted_to_id: int | None
    against_invoice_id: int | None = None
    against_number: str | None = None
    credited: float = 0


class InvoiceOut(InvoiceSummary):
    place_of_supply: str | None
    is_interstate: bool
    subtotal: float
    discount_total: float
    tax_total: float
    cgst: float
    sgst: float
    igst: float
    round_off: float
    notes: str | None
    created_at: datetime
    lines: list[LineOut]
    payments: list["PaymentOut"]
    adjustments: list["NoteRef"] = []


class NoteRef(ORM):
    id: int
    type: str
    number: str
    date: date
    total: float


InvoiceOut.model_rebuild()
