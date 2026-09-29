"""Sales, purchases, estimates and credit/debit notes: creating, changing, removing, converting and settling.

Like every write service: permission and period-lock checks, audit log, flush, and never commit. The caller
commits once, so an action (including composite ones like converting an estimate) is saved whole or not at all.
"""

from datetime import date

from sqlalchemy import Numeric, cast, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict
from app.db.models import Business, Invoice, InvoiceLine, Item, Party, Payment
from app.db.scoping import owned
from app.routers.invoices import repository
from app.routers.invoices.schemas import InvoiceIn, InvoiceUpdate
from app.routers.payments.schemas import PaymentIn
from app.routers.payments.service import DIRECTION, create_payment, lock_invoice, refresh_paid
from app.shared import banklinks
from app.shared.accounting import cash_bank_account
from app.shared.audit import record, snapshot
from app.shared.gst import compute_invoice
from app.shared.numbering import lock_counters
from app.shared.permissions import FULL, READ, WRITE, ensure_open, level, require

# How each document type moves stock. Estimates are only quotes, so they don't. Returns reverse the original.
STOCK_DIRECTION = {"sale": -1, "purchase": 1, "estimate": 0, "credit_note": 1, "debit_note": -1}
COUNTERS = {
    "sale": ("sale_prefix", "next_sale_no"),
    "estimate": ("estimate_prefix", "next_estimate_no"),
    "purchase": ("purchase_prefix", "next_purchase_no"),
    "credit_note": ("credit_note_prefix", "next_credit_note_no"),
    "debit_note": ("debit_note_prefix", "next_debit_note_no"),
}
# A credit note returns a sale; a debit note returns a purchase.
NOTE_AGAINST = {"credit_note": "sale", "debit_note": "purchase"}
LINE_FIELDS = ("item_id", "name", "hsn", "qty", "unit", "rate", "discount_pct", "tax_rate")


def area_for(kind: str) -> str:
    """The permission area a document type belongs to."""
    return "purchases" if kind in ("purchase", "debit_note") else "sales"


def number_taken(db: Session, business: Business, kind: str, number: str, exclude_id: int | None = None) -> bool:
    stmt = select(Invoice.id).where(Invoice.business_id == business.id, Invoice.type == kind, Invoice.number == number)
    if exclude_id:
        stmt = stmt.where(Invoice.id != exclude_id)
    return db.scalar(stmt) is not None


def _next_number(db: Session, business: Business, kind: str) -> str:
    lock_counters(db, business)
    prefix_attr, counter_attr = COUNTERS[kind]
    prefix = getattr(business, prefix_attr) or ""
    n = getattr(business, counter_attr)
    # Skip past numbers the user typed in by hand, so the auto series never collides.
    while number_taken(db, business, kind, f"{prefix}{n}"):
        n += 1
    setattr(business, counter_attr, n + 1)
    return f"{prefix}{n}"


def _apply_stock(db: Session, inv: Invoice, sign: int) -> None:
    """Move stock with one UPDATE per item (stock = stock + change), so concurrent invoices can't overwrite
    each other's quantities the way read-then-write would."""
    factor = STOCK_DIRECTION[inv.type] * sign
    if not factor:
        return
    deltas: dict[int, float] = {}
    for line in inv.lines:
        if line.item_id is not None:
            deltas[line.item_id] = deltas.get(line.item_id, 0) + factor * line.qty
    for item_id, delta in deltas.items():
        db.execute(
            update(Item)
            .where(Item.id == item_id, Item.business_id == inv.business_id, Item.track_stock.is_(True))
            .values(stock_qty=func.round(cast(Item.stock_qty + delta, Numeric(18, 3)), 3))
            .execution_options(synchronize_session=False)
        )
    for obj in list(db.identity_map.values()):  # anything already loaded now has a stale quantity
        if isinstance(obj, Item) and obj.id in deltas:
            db.expire(obj, ["stock_qty"])


def _fill(db: Session, business: Business, inv: Invoice, data: InvoiceUpdate) -> None:
    party = owned(db, Party, data.party_id, business, "Party")
    against = None
    if inv.type in NOTE_AGAINST:
        if party is None:
            raise BadRequest("Pick the party this note is for")
        against = owned(db, Invoice, data.against_invoice_id, business, "Invoice")
        if against is not None:
            if against.type != NOTE_AGAINST[inv.type]:
                raise BadRequest(f"A {inv.type.replace('_', ' ')} must be against a {NOTE_AGAINST[inv.type]}")
            if against.party_id != party.id:
                raise BadRequest(f"{against.number} belongs to a different party")
    inv.against = against
    for line in data.lines:
        owned(db, Item, line.item_id, business, "Item")

    place = data.place_of_supply or (party.state if party else None) or business.state
    interstate = bool(business.state and place and business.state != place)
    calc = compute_invoice([line.model_dump() for line in data.lines], interstate)

    inv.date = data.date
    inv.due_date = data.due_date
    inv.party_id = data.party_id
    inv.party = party
    inv.place_of_supply = place
    inv.is_interstate = interstate
    inv.notes = data.notes
    inv.lines = [InvoiceLine(**line) for line in calc.pop("lines")]
    for k, v in calc.items():
        setattr(inv, k, v)


def create_invoice(db: Session, business: Business, data: InvoiceIn) -> Invoice:
    require(business, area_for(data.type), WRITE)
    ensure_open(business, data.date)
    if data.number:
        if number_taken(db, business, data.type, data.number):
            raise Conflict(f"Number {data.number} is already used")
        number = data.number
    else:
        number = _next_number(db, business, data.type)

    inv = Invoice(business_id=business.id, type=data.type, number=number)
    db.add(inv)  # before _fill links it to another invoice, so the relationship is tracked
    _fill(db, business, inv, data)
    account_id = cash_bank_account(db, business, data.payment_account_id, data.payment_mode).id

    if data.amount_received and data.type in DIRECTION:
        if data.amount_received > inv.total:
            raise BadRequest("Amount received can't exceed the invoice total")
        inv.payments.append(
            Payment(
                business_id=business.id,
                direction=DIRECTION[data.type],
                party_id=inv.party_id,
                date=inv.date,
                amount=data.amount_received,
                mode=data.payment_mode,
                account_id=account_id,
            )
        )
    elif data.type == "sale" and inv.party_id is None:
        # A cash sale with no party has nobody to chase, so it is settled on the spot.
        inv.payments.append(
            Payment(
                business_id=business.id,
                direction="in",
                date=inv.date,
                amount=inv.total,
                mode=data.payment_mode,
                account_id=account_id,
            )
        )
    db.flush()
    refresh_paid(db, inv)
    _apply_stock(db, inv, +1)
    record(db, business, "create", inv)
    return inv


def update_invoice(db: Session, business: Business, invoice_id: int, data: InvoiceUpdate) -> Invoice:
    inv = lock_invoice(db, business, invoice_id)
    require(business, area_for(inv.type), WRITE)
    ensure_open(business, inv.date, data.date)
    before = snapshot(inv)
    if data.number and data.number != inv.number:
        if number_taken(db, business, inv.type, data.number, exclude_id=inv.id):
            raise Conflict(f"Number {data.number} is already used")
        inv.number = data.number

    _apply_stock(db, inv, -1)
    _fill(db, business, inv, data)
    if inv.type == "sale" and inv.party_id is None and len(inv.payments) == 1:
        # Keep an edited cash sale settled, matching how it was created.
        inv.payments[0].amount = inv.total
        banklinks.unlink(db, "payment", inv.payments[0].id)
    refresh_paid(db, inv)
    if inv.total + 0.005 < inv.amount_paid:
        raise BadRequest("New total is less than the amount already paid. Remove a payment first.")
    for p in inv.payments:
        p.party_id = inv.party_id
    db.flush()
    _apply_stock(db, inv, +1)
    record(db, business, "update", inv, before)
    return inv


def delete_invoice(db: Session, business: Business, invoice_id: int) -> None:
    inv = lock_invoice(db, business, invoice_id)
    require(business, area_for(inv.type), FULL)
    # Its payments go with it, so their dates must be open too.
    ensure_open(business, inv.date, *(p.date for p in inv.payments))
    record(db, business, "delete", inv, snapshot(inv))
    for p in inv.payments:
        banklinks.unlink(db, "payment", p.id)
    _apply_stock(db, inv, -1)
    db.delete(inv)


def convert_estimate(db: Session, business: Business, estimate_id: int) -> Invoice:
    est = lock_invoice(db, business, estimate_id)  # a double click can't convert it twice
    if est.type != "estimate":
        raise BadRequest("Only estimates can be converted")
    if est.converted_to_id:
        raise Conflict("This estimate was already converted")
    sale = create_invoice(
        db,
        business,
        InvoiceIn(
            type="sale",
            date=date.today(),
            party_id=est.party_id,
            place_of_supply=est.place_of_supply,
            notes=est.notes,
            lines=[{k: getattr(line, k) for k in LINE_FIELDS} for line in est.lines],
        ),
    )
    before = snapshot(est)
    db.flush()
    est.converted_to_id = sale.id
    record(db, business, "update", est, before)
    return sale


def settle_invoice(
    db: Session, business: Business, invoice_id: int, paid_on: date, mode: str, account_id: int | None
) -> Payment:
    """Record the full balance of a sale or purchase as paid."""
    inv = owned(db, Invoice, invoice_id, business, "Invoice")
    direction = DIRECTION.get(inv.type)
    if direction is None:
        raise BadRequest(f"{inv.number} doesn't take payments")
    if inv.balance_due <= 0.005:
        raise BadRequest(f"{inv.number} is already paid")
    return create_payment(
        db,
        business,
        PaymentIn(
            direction=direction,
            invoice_id=inv.id,
            party_id=inv.party_id,
            date=paid_on,
            amount=inv.balance_due,
            mode=mode,
            account_id=account_id,
        ),
    )


def list_invoices(
    db: Session,
    business: Business,
    *,
    type: str | None,
    party_id: int | None,
    status: str | None,
    q: str | None,
    date_from: date | None,
    date_to: date | None,
) -> list[Invoice]:
    """Only the document types this role may read; asking for another is refused."""
    readable = [k for k in COUNTERS if level(business, area_for(k)) >= READ]
    if not readable or (type and type not in readable):
        require(business, area_for(type or "sale"), READ)
    rows = repository.search(
        db, business.id, types=readable, type=type, party_id=party_id, q=q, date_from=date_from, date_to=date_to
    )
    return [r for r in rows if r.status == status] if status else rows


def get_invoice(db: Session, business: Business, invoice_id: int) -> Invoice:
    inv = owned(db, Invoice, invoice_id, business, "Invoice")
    require(business, area_for(inv.type), READ)
    return inv
