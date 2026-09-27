from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, Invoice, Party, Payment
from ..schemas import PaymentIn, PaymentOut
from ..security import get_business
from ..services.permissions import FULL, ensure_open, ensure_opening_editable, guard, require
from ..services.accounting import cash_bank_account
from ..services.audit import record, snapshot
from ..services.gst import r2
from .common import in_range, owned, run_bulk

router = APIRouter(prefix="/payments", dependencies=[guard("payments")], tags=["payments"])


@router.get("", response_model=list[PaymentOut])
def list_payments(
    direction: str | None = None,
    party_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Payment)
        .options(selectinload(Payment.party), selectinload(Payment.invoice), selectinload(Payment.account))
        .where(Payment.business_id == business.id, *in_range(Payment.date, date_from, date_to))
        .order_by(Payment.date.desc(), Payment.id.desc())
    )
    if direction:
        stmt = stmt.where(Payment.direction == direction)
    if party_id:
        stmt = stmt.where(Payment.party_id == party_id)
    return db.scalars(stmt).all()


@router.post("", response_model=PaymentOut, status_code=201)
def create(data: PaymentIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    ensure_open(business, data.date)
    owned(db, Party, data.party_id, business, "Party")
    invoice = owned(db, Invoice, data.invoice_id, business, "Invoice")
    party_id = data.party_id
    if invoice:
        expected = {"sale": "in", "purchase": "out"}.get(invoice.type)
        if expected is None:
            raise HTTPException(400, f"Payments can't be recorded against a {invoice.type.replace('_', ' ')}; record a refund on account")
        if expected != data.direction:
            raise HTTPException(400, f"A {invoice.type} can't take a payment '{data.direction}'")
        if data.amount > invoice.balance_due + 0.005:
            raise HTTPException(400, f"Amount exceeds the balance due ({invoice.balance_due:.2f})")
        party_id = invoice.party_id
    elif party_id is None:
        raise HTTPException(400, "Pick a party or an invoice")

    account = cash_bank_account(db, business, data.account_id, data.mode)
    payment = Payment(business_id=business.id, **{**data.model_dump(), "party_id": party_id, "account_id": account.id})
    db.add(payment)
    if invoice:
        invoice.amount_paid = r2(invoice.amount_paid + data.amount)
    record(db, business, "create", payment)
    db.commit()
    db.refresh(payment)
    return payment


@router.delete("/{payment_id}", status_code=204)
def delete(payment_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    payment = owned(db, Payment, payment_id, business, "Payment")
    ensure_open(business, payment.date)
    record(db, business, "delete", payment, snapshot(payment))
    if payment.invoice:
        payment.invoice.amount_paid = r2(payment.invoice.amount_paid - payment.amount)
    db.delete(payment)
    db.commit()
    return Response(status_code=204)


class PaymentBulkIn(BaseModel):
    ids: list[int]


@router.post("/bulk-delete")
def bulk_delete(data: PaymentBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "payments", FULL)
    return run_bulk(db, data.ids, lambda i: delete(i, business, db))
