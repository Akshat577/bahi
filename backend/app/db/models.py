from datetime import UTC, date, datetime

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumped on password change; tokens carry it, so older tokens stop working.
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    email_verified: Mapped[bool] = mapped_column(default=False, server_default=sa_false())
    # Google's stable account id, once the user has signed in with Google.
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, default=None)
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
    next_journal_no: Mapped[int] = mapped_column(default=1)
    credit_note_prefix: Mapped[str] = mapped_column(String(20), default="CN-")
    next_credit_note_no: Mapped[int] = mapped_column(default=1)
    debit_note_prefix: Mapped[str] = mapped_column(String(20), default="DN-")
    next_debit_note_no: Mapped[int] = mapped_column(default=1)
    bank_details: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    # How invoices are printed: layout, colour, logo, what to show. See routers/business/schemas.py InvoiceFormat.
    invoice_format: Mapped[dict | None] = mapped_column(JSON, default=None)
    # Nothing dated on or before this day can be created, changed or deleted.
    lock_date: Mapped[date | None]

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
    last_reminded_at: Mapped[datetime | None]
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
    """Sales, purchases, estimates and credit/debit notes share one table; `type` tells them apart.

    A credit note is a sale return (it reduces what a customer owes); a debit note is a purchase return.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("business_id", "type", "number"),
        Index("ix_invoices_business_date", "business_id", "date"),
    )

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
    converted_to_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), index=True)
    # For credit/debit notes: the sale or purchase being returned against.
    against_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    party: Mapped[Party | None] = relationship()
    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.id"
    )
    payments: Mapped[list["Payment"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")
    against: Mapped["Invoice | None"] = relationship(
        remote_side="Invoice.id", foreign_keys="Invoice.against_invoice_id", back_populates="adjustments"
    )
    adjustments: Mapped[list["Invoice"]] = relationship(
        foreign_keys="Invoice.against_invoice_id", back_populates="against", order_by="Invoice.id"
    )

    @property
    def party_name(self) -> str:
        return self.party.name if self.party else "Cash"

    @property
    def is_note(self) -> bool:
        return self.type in ("credit_note", "debit_note")

    @property
    def credited(self) -> float:
        """Credit/debit notes raised against this sale or purchase."""
        return round(sum(n.total for n in self.adjustments), 2) if self.type in ("sale", "purchase") else 0.0

    @property
    def against_number(self) -> str | None:
        return self.against.number if self.against else None

    @property
    def balance_due(self) -> float:
        if self.type == "estimate" or self.is_note:
            return 0.0  # notes settle through the party's balance, not on their own
        return max(round(self.total - self.amount_paid - self.credited, 2), 0.0)

    @property
    def status(self) -> str:
        if self.type == "estimate":
            return "converted" if self.converted_to_id else "open"
        if self.is_note:
            return "issued"
        if self.balance_due <= 0.005:
            return "paid"
        if self.due_date and self.due_date < date.today():
            return "overdue"
        return "partial" if self.amount_paid > 0 else "unpaid"


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"), index=True)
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
    __table_args__ = (Index("ix_payments_business_date", "business_id", "date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # "in" = received, "out" = paid
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), index=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    date: Mapped[date]
    amount: Mapped[float]
    mode: Mapped[str] = mapped_column(String(20), default="cash")
    # The cash or bank account the money went into or came out of.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), index=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    party: Mapped[Party | None] = relationship()
    invoice: Mapped[Invoice | None] = relationship(back_populates="payments")
    account: Mapped["Account | None"] = relationship()

    @property
    def account_name(self) -> str | None:
        return self.account.name if self.account else None

    @property
    def party_name(self) -> str:
        return self.party.name if self.party else "Cash"

    @property
    def invoice_number(self) -> str | None:
        return self.invoice.number if self.invoice else None


class Expense(Base):
    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_business_date", "business_id", "date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    # Also the name of the expense account it posts to (see services/accounting.expense_account).
    category: Mapped[str] = mapped_column(String(100))
    date: Mapped[date]
    amount: Mapped[float]
    mode: Mapped[str] = mapped_column(String(20), default="cash")
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), index=True)  # paid from
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    account: Mapped["Account | None"] = relationship()

    @property
    def account_name(self) -> str | None:
        return self.account.name if self.account else None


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


class Account(Base):
    """A ledger account. System accounts (system_key set) are created for every business and can't be deleted."""

    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("business_id", "system_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))  # asset | liability | equity | income | expense
    subtype: Mapped[str | None] = mapped_column(String(20))  # cash | bank | receivable | payable | tax
    system_key: Mapped[str | None] = mapped_column(String(30))
    # Debit-positive: an asset's opening balance is positive, a liability's negative.
    opening_balance: Mapped[float] = mapped_column(default=0)
    details: Mapped[str | None] = mapped_column(Text)  # e.g. bank account number and IFSC
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    @property
    def is_system(self) -> bool:
        return self.system_key is not None


class JournalEntry(Base):
    """A manual journal voucher. Sales, purchases, payments and expenses post automatically and aren't stored here."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        Index("ix_journal_entries_business_date", "business_id", "date"),
        Index("uq_journal_entries_business_number", "business_id", "number", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[str] = mapped_column(String(30))
    date: Mapped[date]
    narration: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan", order_by="JournalLine.id"
    )

    @property
    def total(self) -> float:
        return round(sum(line.debit for line in self.lines), 2)


class JournalLine(Base):
    __tablename__ = "journal_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    # Required on Sundry Debtors/Creditors lines, so the party's balance moves too.
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), index=True)
    debit: Mapped[float] = mapped_column(default=0)
    credit: Mapped[float] = mapped_column(default=0)

    entry: Mapped[JournalEntry] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship()
    party: Mapped[Party | None] = relationship()

    @property
    def account_name(self) -> str:
        return self.account.name

    @property
    def party_name(self) -> str | None:
        return self.party.name if self.party else None


class Membership(Base):
    """Who can use a business, and in what role. The owner has a membership too."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "business_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # owner | accountant | staff | ca
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()
    business: Mapped[Business] = relationship()


class BankStatement(Base):
    """One uploaded statement file for a cash/bank account."""

    __tablename__ = "bank_statements"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(10))  # csv | xlsx | pdf
    period_from: Mapped[date | None]
    period_to: Mapped[date | None]
    closing_balance: Mapped[float | None]
    uploaded_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lines: Mapped[list["BankLine"]] = relationship(back_populates="statement", cascade="all, delete-orphan")


class BankLine(Base):
    """A statement row, and what it was reconciled to.

    status: unmatched (needs review) | matched (to an entry already in the books) |
            booked (an entry was created from it) | ignored
    """

    __tablename__ = "bank_lines"
    __table_args__ = (
        UniqueConstraint("account_id", "fingerprint"),
        Index("ix_bank_lines_match", "business_id", "match_type", "match_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    statement_id: Mapped[int] = mapped_column(ForeignKey("bank_statements.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    date: Mapped[date]
    description: Mapped[str] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(String(100))
    amount: Mapped[float]  # positive = money in, negative = money out
    balance: Mapped[float | None]  # running balance printed on the statement
    fingerprint: Mapped[str] = mapped_column(String(64))  # stops the same row being imported twice
    status: Mapped[str] = mapped_column(String(12), default="unmatched", index=True)
    match_type: Mapped[str | None] = mapped_column(String(10))  # payment | expense | journal
    match_id: Mapped[int | None]
    # {"kind", "party_id", "account_id", "account_name", "confidence", "source", "reason"}
    suggestion: Mapped[dict | None] = mapped_column(JSON)
    # What the user actually booked, so similar lines can be suggested the same way next time.
    booked_as: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    statement: Mapped[BankStatement] = relationship(back_populates="lines")


class GstrImport(Base):
    """A GSTR-2B (or 2A) file downloaded from the GST portal, normalised into a list of supplier documents."""

    __tablename__ = "gstr_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(5))  # 2B | 2A
    period: Mapped[str] = mapped_column(String(6))  # MMYYYY, as the portal writes it
    filename: Mapped[str] = mapped_column(String(255))
    docs: Mapped[list] = mapped_column(JSON)
    uploaded_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class GstinCache(Base):
    """Taxpayer details fetched from the GST network, shared by all businesses. Saves paid lookups."""

    __tablename__ = "gstin_cache"

    gstin: Mapped[str] = mapped_column(String(15), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)


class TallyLedgerName(Base):
    """What a Bahi account or party is called in the client's Tally, and which Tally group it sits in.

    Only set when it differs from the default, e.g. Tally already has "HDFC Bank A/c" for our "HDFC Current A/c".
    """

    __tablename__ = "tally_ledger_names"
    __table_args__ = (UniqueConstraint("business_id", "kind", "ref_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # account | party | walkin
    ref_id: Mapped[int] = mapped_column(default=0)
    tally_name: Mapped[str | None] = mapped_column(String(200))
    tally_group: Mapped[str | None] = mapped_column(String(100))


class TallySyncKey(Base):
    """A key the Tally connector on a CA's PC uses to fetch this business's export. Only its hash is stored."""

    __tablename__ = "tally_sync_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
