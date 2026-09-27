from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

InvoiceType = Literal["sale", "purchase", "estimate"]
PartyType = Literal["customer", "supplier"]
PaymentMode = Literal["cash", "upi", "bank", "cheque", "card"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ---

class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=6, max_length=128)
    business_name: str = Field(min_length=1, max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(ORM):
    id: int
    name: str
    email: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- business ---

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
    bank_details: str | None = None
    terms: str | None = None


class BusinessOut(BusinessIn, ORM):
    id: int
    next_sale_no: int
    next_estimate_no: int
    next_purchase_no: int


class MeOut(BaseModel):
    user: UserOut
    business: BusinessOut


# --- parties ---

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
    balance: float = 0


class LedgerEntry(BaseModel):
    date: date
    kind: str
    ref: str | None
    invoice_id: int | None = None
    debit: float = 0   # increases what the party owes us
    credit: float = 0  # decreases it
    balance: float


class LedgerOut(BaseModel):
    party: PartyOut
    entries: list[LedgerEntry]
    closing_balance: float


# --- items ---

class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = None
    hsn: str | None = None
    unit: str = "PCS"
    sale_price: float = Field(default=0, ge=0)
    purchase_price: float = Field(default=0, ge=0)
    tax_rate: float = Field(default=0, ge=0, le=100)
    stock_qty: float = 0
    low_stock_alert: float = Field(default=0, ge=0)
    track_stock: bool = True


class ItemOut(ItemIn, ORM):
    id: int


# --- invoices ---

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
    lines: list[LineIn] = Field(min_length=1)


class InvoiceIn(InvoiceUpdate):
    type: InvoiceType
    amount_received: float = Field(default=0, ge=0)
    payment_mode: PaymentMode = "cash"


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


# --- payments ---

class PaymentIn(BaseModel):
    direction: Literal["in", "out"]
    party_id: int | None = None
    invoice_id: int | None = None
    date: date
    amount: float = Field(gt=0)
    mode: PaymentMode = "cash"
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
    reference: str | None
    notes: str | None


InvoiceOut.model_rebuild()


# --- expenses ---

class ExpenseIn(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    date: date
    amount: float = Field(gt=0)
    mode: PaymentMode = "cash"
    notes: str | None = None


class ExpenseOut(ExpenseIn, ORM):
    id: int


# --- audit ---

class AuditOut(ORM):
    id: int
    created_at: datetime
    user_name: str
    action: str
    entity_type: str
    entity_id: int
    label: str
    changes: dict[str, list]
    exists: bool = True  # whether the record can still be opened

    @field_serializer("created_at")
    def _utc(self, value: datetime) -> str:
        # SQLite drops the timezone; stored values are UTC, so say so for the browser.
        return value.replace(tzinfo=None).isoformat() + "Z"


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
