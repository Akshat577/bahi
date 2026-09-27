from datetime import date

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, Invoice, InvoiceLine, Item, Party, Payment
from ..schemas import InvoiceIn, InvoiceOut, InvoiceSummary, InvoiceUpdate, PaymentIn, PaymentMode
from ..security import get_business
from ..services.permissions import FULL, READ, WRITE, ensure_open, level, require
from ..services.accounting import cash_bank_account
from ..services.audit import record, snapshot
from ..services.gst import compute_invoice, r2
from .common import in_range, owned, run_bulk

router = APIRouter(prefix="/invoices", tags=["invoices"])

# How each document type moves stock. Estimates are only quotes, so they don't. Returns reverse the original.
STOCK_DIRECTION = {"sale": -1, "purchase": 1, "estimate": 0, "credit_note": 1, "debit_note": -1}
_COUNTERS = {
    "sale": ("sale_prefix", "next_sale_no"),
    "estimate": ("estimate_prefix", "next_estimate_no"),
    "purchase": ("purchase_prefix", "next_purchase_no"),
    "credit_note": ("credit_note_prefix", "next_credit_note_no"),
    "debit_note": ("debit_note_prefix", "next_debit_note_no"),
}
# A credit note returns a sale; a debit note returns a purchase.
NOTE_AGAINST = {"credit_note": "sale", "debit_note": "purchase"}


def _area(kind: str) -> str:
    return "purchases" if kind in ("purchase", "debit_note") else "sales"


def _number_taken(db: Session, business: Business, kind: str, number: str, exclude_id: int | None = None) -> bool:
    stmt = select(Invoice.id).where(
        Invoice.business_id == business.id, Invoice.type == kind, Invoice.number == number
    )
    if exclude_id:
        stmt = stmt.where(Invoice.id != exclude_id)
    return db.scalar(stmt) is not None


def _next_number(db: Session, business: Business, kind: str) -> str:
    prefix_attr, counter_attr = _COUNTERS[kind]
    prefix = getattr(business, prefix_attr) or ""
    n = getattr(business, counter_attr)
    # Skip past numbers the user typed in by hand, so the auto series never collides.
    while _number_taken(db, business, kind, f"{prefix}{n}"):
        n += 1
    setattr(business, counter_attr, n + 1)
    return f"{prefix}{n}"


def _apply_stock(db: Session, inv: Invoice, sign: int) -> None:
    factor = STOCK_DIRECTION[inv.type] * sign
    if not factor:
        return
    for line in inv.lines:
        if line.item_id is None:
            continue
        item = db.get(Item, line.item_id)
        if item and item.track_stock:
            item.stock_qty = round(item.stock_qty + factor * line.qty, 3)


def _fill(db: Session, business: Business, inv: Invoice, data: InvoiceUpdate) -> None:
    party = owned(db, Party, data.party_id, business, "Party")
    against = None
    if inv.type in NOTE_AGAINST:
        if party is None:
            raise HTTPException(400, "Pick the party this note is for")
        against = owned(db, Invoice, data.against_invoice_id, business, "Invoice")
        if against is not None:
            if against.type != NOTE_AGAINST[inv.type]:
                raise HTTPException(400, f"A {inv.type.replace('_', ' ')} must be against a {NOTE_AGAINST[inv.type]}")
            if against.party_id != party.id:
                raise HTTPException(400, f"{against.number} belongs to a different party")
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


def _refresh_paid(inv: Invoice) -> None:
    inv.amount_paid = r2(sum(p.amount for p in inv.payments))


def _load(db: Session, business: Business, invoice_id: int) -> Invoice:
    return owned(db, Invoice, invoice_id, business, "Invoice")


@router.get("", response_model=list[InvoiceSummary])
def list_invoices(
    type: str | None = None,
    party_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Invoice)
        .options(selectinload(Invoice.party), selectinload(Invoice.adjustments), selectinload(Invoice.against))
        .where(Invoice.business_id == business.id, *in_range(Invoice.date, date_from, date_to))
        .order_by(Invoice.date.desc(), Invoice.id.desc())
    )
    readable = [k for k in _COUNTERS if level(business, _area(k)) >= READ]
    if not readable or (type and type not in readable):
        require(business, _area(type or "sale"), READ)
    stmt = stmt.where(Invoice.type.in_(readable))
    if type:
        stmt = stmt.where(Invoice.type == type)
    if party_id:
        stmt = stmt.where(Invoice.party_id == party_id)
    if q:
        stmt = stmt.outerjoin(Party).where(Invoice.number.ilike(f"%{q}%") | Party.name.ilike(f"%{q}%"))
    rows = db.scalars(stmt).all()
    if status:
        rows = [r for r in rows if r.status == status]
    return rows


@router.post("", response_model=InvoiceOut, status_code=201)
def create(data: InvoiceIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, _area(data.type), WRITE)
    ensure_open(business, data.date)
    if data.number:
        if _number_taken(db, business, data.type, data.number):
            raise HTTPException(409, f"Number {data.number} is already used")
        number = data.number
    else:
        number = _next_number(db, business, data.type)

    inv = Invoice(business_id=business.id, type=data.type, number=number)
    db.add(inv)  # before _fill links it to another invoice, so the relationship is tracked
    _fill(db, business, inv, data)
    account_id = cash_bank_account(db, business, data.payment_account_id, data.payment_mode).id

    if data.amount_received and data.type in ("sale", "purchase"):
        if data.amount_received > inv.total:
            raise HTTPException(400, "Amount received can't exceed the invoice total")
        inv.payments.append(
            Payment(
                business_id=business.id,
                direction="in" if data.type == "sale" else "out",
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
            Payment(business_id=business.id, direction="in", date=inv.date, amount=inv.total, mode=data.payment_mode,
                    account_id=account_id)
        )
    _refresh_paid(inv)

    db.add(inv)
    _apply_stock(db, inv, +1)
    record(db, business, "create", inv)
    db.commit()
    return inv


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv = _load(db, business, invoice_id)
    require(business, _area(inv.type), READ)
    return inv


@router.put("/{invoice_id}", response_model=InvoiceOut)
def update(
    invoice_id: int, data: InvoiceUpdate, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    inv = _load(db, business, invoice_id)
    require(business, _area(inv.type), WRITE)
    ensure_open(business, inv.date, data.date)
    before = snapshot(inv)
    if data.number and data.number != inv.number:
        if _number_taken(db, business, inv.type, data.number, exclude_id=inv.id):
            raise HTTPException(409, f"Number {data.number} is already used")
        inv.number = data.number

    _apply_stock(db, inv, -1)
    _fill(db, business, inv, data)
    if inv.type == "sale" and inv.party_id is None and len(inv.payments) == 1:
        # Keep an edited cash sale settled, matching how it was created.
        inv.payments[0].amount = inv.total
        _refresh_paid(inv)
    if inv.total + 0.005 < inv.amount_paid:
        raise HTTPException(400, "New total is less than the amount already paid. Remove a payment first.")
    for p in inv.payments:
        p.party_id = inv.party_id
    db.flush()
    _apply_stock(db, inv, +1)
    record(db, business, "update", inv, before)
    db.commit()
    return inv


@router.delete("/{invoice_id}", status_code=204)
def delete(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv = _load(db, business, invoice_id)
    require(business, _area(inv.type), FULL)
    ensure_open(business, inv.date)
    record(db, business, "delete", inv, snapshot(inv))
    _apply_stock(db, inv, -1)
    db.delete(inv)
    db.commit()
    return Response(status_code=204)


@router.post("/{invoice_id}/convert", response_model=InvoiceOut, status_code=201)
def convert_estimate(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    est = _load(db, business, invoice_id)
    if est.type != "estimate":
        raise HTTPException(400, "Only estimates can be converted")
    if est.converted_to_id:
        raise HTTPException(409, "This estimate was already converted")

    data = InvoiceIn(
        type="sale",
        date=date.today(),
        party_id=est.party_id,
        place_of_supply=est.place_of_supply,
        notes=est.notes,
        lines=[
            {k: getattr(line, k) for k in ("item_id", "name", "hsn", "qty", "unit", "rate", "discount_pct", "tax_rate")}
            for line in est.lines
        ],
    )
    sale = create(data, business, db)
    before = snapshot(est)
    est.converted_to_id = sale.id
    record(db, business, "update", est, before)
    db.commit()
    return sale


class InvoiceBulkIn(BaseModel):
    ids: list[int]
    action: Literal["delete", "mark_paid", "convert"]
    paid_on: date | None = None  # payment date for mark_paid; today if empty
    mode: PaymentMode = "bank"
    account_id: int | None = None


@router.post("/bulk")
def bulk(data: InvoiceBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Delete, settle in full, or convert (estimates) many documents at once."""
    from . import payments as payments_api

    if data.action == "delete":
        return run_bulk(db, data.ids, lambda i: delete(i, business, db))
    if data.action == "convert":
        def convert(i: int):
            if _load(db, business, i).type != "estimate":
                raise HTTPException(400, "Only estimates can be converted")
            convert_estimate(i, business, db)
        return run_bulk(db, data.ids, convert)

    require(business, "payments", WRITE)
    paid_on = data.paid_on or date.today()

    def settle(i: int):
        inv = _load(db, business, i)
        direction = {"sale": "in", "purchase": "out"}.get(inv.type)
        if direction is None:
            raise HTTPException(400, f"{inv.number} doesn't take payments")
        if inv.balance_due <= 0.005:
            raise HTTPException(400, f"{inv.number} is already paid")
        payments_api.create(PaymentIn(
            direction=direction, invoice_id=inv.id, party_id=inv.party_id, date=paid_on, amount=inv.balance_due,
            mode=data.mode, account_id=data.account_id,
        ), business, db)

    return run_bulk(db, data.ids, settle)
