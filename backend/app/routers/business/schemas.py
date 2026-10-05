from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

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


IMAGE_PREFIXES = ("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")
MAX_IMAGE_CHARS = 400_000  # about 300 KB; the settings page shrinks images well below this


class InvoiceFormat(BaseModel):
    """How invoices print. Every field has a default, so a business that never set one prints as before."""

    template: Literal["classic", "modern", "compact", "thermal"] = "classic"
    paper: Literal["a4", "a5", "thermal80"] = "a4"
    accent: str = Field(default="#1d4ed8", pattern=r"^#[0-9a-fA-F]{6}$")
    title: str = Field(
        default="Tax Invoice", min_length=1, max_length=40
    )  # e.g. "Bill of Supply" if not GST-registered
    estimate_title: str = Field(default="Estimate / Quotation", min_length=1, max_length=40)
    logo: str | None = None  # data: URL
    signature: str | None = None  # data: URL of a signature or stamp
    upi_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.]{1,64}$")
    footer: str | None = Field(default=None, max_length=200)
    copies: Literal[1, 2, 3] = 1  # Original / Duplicate / Triplicate, as GST rules ask for goods
    show_hsn: bool = True
    show_tax_summary: bool = True
    show_amount_in_words: bool = True
    show_bank_details: bool = True
    show_terms: bool = True
    show_signature: bool = True
    show_payment_status: bool = True
    show_upi_qr: bool = True

    @field_validator("logo", "signature")
    @classmethod
    def _image(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not v.startswith(IMAGE_PREFIXES):
            raise ValueError("must be a PNG, JPEG or WebP image")
        if len(v) > MAX_IMAGE_CHARS:
            raise ValueError("image is too large (keep it under 300 KB)")
        return v

    @field_validator("upi_id", "footer", mode="before")
    @classmethod
    def _blank(cls, v):
        return v.strip() or None if isinstance(v, str) else v


class BusinessOut(BusinessIn, ORM):
    id: int
    next_sale_no: int
    next_estimate_no: int
    next_purchase_no: int
    next_credit_note_no: int
    next_debit_note_no: int
    lock_date: date | None = None
    invoice_format: InvoiceFormat = InvoiceFormat()

    @field_validator("invoice_format", mode="before")
    @classmethod
    def _format_defaults(cls, v):
        return v or {}


class BusinessRef(BaseModel):
    id: int
    name: str
    role: str
