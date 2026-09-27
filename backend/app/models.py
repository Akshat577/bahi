from datetime import date, datetime, timezone

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    business: Mapped["Business"] = relationship(back_populates="owner", uselist=False, cascade="all, delete-orphan")


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(String(60))
    sale_prefix: Mapped[str] = mapped_column(String(20), default="INV-")
    next_sale_no: Mapped[int] = mapped_column(default=1)
    estimate_prefix: Mapped[str] = mapped_column(String(20), default="EST-")
    next_estimate_no: Mapped[int] = mapped_column(default=1)
    purchase_prefix: Mapped[str] = mapped_column(String(20), default="PUR-")
    next_purchase_no: Mapped[int] = mapped_column(default=1)
    bank_details: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)

    owner: Mapped[User] = relationship(back_populates="business")


class Party(Base):
    __tablename__ = "parties"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    party_type: Mapped[str] = mapped_column(String(20), default="customer")
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    gstin: Mapped[str | None] = mapped_column(String(15))
    address: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(String(60))
    # Positive: the party owes us. Negative: we owe the party.
    opening_balance: Mapped[float] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str | None] = mapped_column(String(50))
    hsn: Mapped[str | None] = mapped_column(String(20))
    unit: Mapped[str] = mapped_column(String(20), default="PCS")
    sale_price: Mapped[float] = mapped_column(default=0)
    purchase_price: Mapped[float] = mapped_column(default=0)
    tax_rate: Mapped[float] = mapped_column(default=0)
    stock_qty: Mapped[float] = mapped_column(default=0)
    low_stock_alert: Mapped[float] = mapped_column(default=0)
    track_stock: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Invoice(Base):
    """Sale invoices, purchase bills and estimates share one table; `type` tells them apart."""

    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("business_id", "type", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20), index=True)
    number: Mapped[str] = mapped_column(String(50))
    date: Mapped[date]
    due_date: Mapped[date | None]
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), index=True)
    place_of_supply: Mapped[str | None] = mapped_column(String(60))
    is_interstate: Mapped[bool] = mapped_column(default=False)
    subtotal: Mapped[float] = mapped_column(default=0)
    discount_total: Mapped[float] = mapped_column(default=0)
    tax_total: Mapped[float] = mapped_column(default=0)
    cgst: Mapped[float] = mapped_column(default=0)
    sgst: Mapped[float] = mapped_column(default=0)
    igst: Mapped[float] = mapped_column(default=0)
    round_off: Mapped[float] = mapped_column(default=0)
    total: Mapped[float] = mapped_column(default=0)
    amount_paid: Mapped[float] = mapped_column(default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    converted_to_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    party: Mapped[Party | None] = relationship()
    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.id"
    )
    payments: Mapped[list["Payment"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")

    @property
    def party_name(self) -> str:
        return self.party.name if self.party else "Cash"

    @property
    def balance_due(self) -> float:
        return 0.0 if self.type == "estimate" else round(self.total - self.amount_paid, 2)

    @property
    def status(self) -> str:
        if self.type == "estimate":
            return "converted" if self.converted_to_id else "open"
        if self.balance_due <= 0.005:
            return "paid"
        if self.due_date and self.due_date < date.today():
            return "overdue"
        return "partial" if self.amount_paid > 0 else "unpaid"


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    hsn: Mapped[str | None] = mapped_column(String(20))
    qty: Mapped[float]
    unit: Mapped[str | None] = mapped_column(String(20))
    rate: Mapped[float]
    discount_pct: Mapped[float] = mapped_column(default=0)
    tax_rate: Mapped[float] = mapped_column(default=0)
    taxable: Mapped[float] = mapped_column(default=0)
    tax_amount: Mapped[float] = mapped_column(default=0)
    amount: Mapped[float] = mapped_column(default=0)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # "in" = received, "out" = paid
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), index=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    date: Mapped[date]
    amount: Mapped[float]
    mode: Mapped[str] = mapped_column(String(20), default="cash")
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    party: Mapped[Party | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship(back_populates="payments")

    @property
    def party_name(self) -> str:
        return self.party.name if self.party else "Cash"

    @property
    def invoice_number(self) -> str | None:
        return self.invoice.number if self.invoice else None


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(100))
    date: Mapped[date]
    amount: Mapped[float]
    mode: Mapped[str] = mapped_column(String(20), default="cash")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditLog(Base):
    """Append-only record of every change. Nothing in the API updates or deletes these rows."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    # Kept as plain values, not foreign keys, so the trail survives the user or record being deleted.
    user_id: Mapped[int | None]
    user_name: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(10))  # create | update | delete
    entity_type: Mapped[str] = mapped_column(String(20), index=True)
    entity_id: Mapped[int] = mapped_column(index=True)
    label: Mapped[str] = mapped_column(String(255))
    # {field: [before, after]}; before is null on create, after is null on delete.
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
