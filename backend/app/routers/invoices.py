from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, Invoice, Party
from ..schemas import InvoiceIn, InvoiceOut, InvoiceSummary, InvoiceUpdate, PaymentMode
from ..security import get_business
from ..services import invoices as inv_svc
from ..services.permissions import READ, WRITE, level, require
from .common import in_range, owned, run_bulk

# The rules live in services/invoices.py; this module maps them to HTTP and commits.
router = APIRouter(prefix="/invoices", tags=["invoices"])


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
    readable = [k for k in inv_svc.COUNTERS if level(business, inv_svc.area_for(k)) >= READ]
    if not readable or (type and type not in readable):
        require(business, inv_svc.area_for(type or "sale"), READ)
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
    inv = inv_svc.create_invoice(db, business, data)
    db.commit()
    return inv


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv = owned(db, Invoice, invoice_id, business, "Invoice")
    require(business, inv_svc.area_for(inv.type), READ)
    return inv


@router.put("/{invoice_id}", response_model=InvoiceOut)
def update(
    invoice_id: int, data: InvoiceUpdate, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    inv = inv_svc.update_invoice(db, business, invoice_id, data)
    db.commit()
    return inv


@router.delete("/{invoice_id}", status_code=204)
def delete(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv_svc.delete_invoice(db, business, invoice_id)
    db.commit()
    return Response(status_code=204)


@router.post("/{invoice_id}/convert", response_model=InvoiceOut, status_code=201)
def convert_estimate(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    sale = inv_svc.convert_estimate(db, business, invoice_id)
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
    """Delete, settle in full, or convert (estimates) many documents at once. Each one is saved on its own."""
    if data.action == "delete":
        return run_bulk(db, data.ids, lambda i: inv_svc.delete_invoice(db, business, i))
    if data.action == "convert":
        return run_bulk(db, data.ids, lambda i: inv_svc.convert_estimate(db, business, i))
    require(business, "payments", WRITE)
    paid_on = data.paid_on or date.today()
    return run_bulk(
        db, data.ids, lambda i: inv_svc.settle_invoice(db, business, i, paid_on, data.mode, data.account_id)
    )
