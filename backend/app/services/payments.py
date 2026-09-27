"""Payments in and out. Like every write service: checks, audit, flush, and never commit (the caller does)."""

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Business, Invoice, Party, Payment
from ..schemas import PaymentIn
from . import banklinks
from .accounting import cash_bank_account
from .audit import record, snapshot
from .gst import r2
from .ownership import owned
from .permissions import FULL, WRITE, ensure_open, require

# Which way money moves against each kind of document.
DIRECTION = {"sale": "in", "purchase": "out"}


def refresh_paid(db: Session, invoice: Invoice) -> None:
    """Recompute from the payments themselves, so concurrent payments can't overwrite each other's totals."""
    db.flush()
    total = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.invoice_id == invoice.id))
    invoice.amount_paid = r2(total)


def lock_invoice(db: Session, business: Business, invoice_id: int) -> Invoice:
    """Load an invoice with a row lock (PostgreSQL), so two payments on it are applied one after the other."""
    owned(db, Invoice, invoice_id, business, "Invoice")
    return db.scalar(
        select(Invoice).where(Invoice.id == invoice_id).with_for_update().execution_options(populate_existing=True)
    )


def create_payment(db: Session, business: Business, data: PaymentIn) -> Payment:
    require(business, "payments", WRITE)
    ensure_open(business, data.date)
    owned(db, Party, data.party_id, business, "Party")
    invoice = lock_invoice(db, business, data.invoice_id) if data.invoice_id else None
    party_id = data.party_id
    if invoice:
        expected = DIRECTION.get(invoice.type)
        if expected is None:
            raise HTTPException(
                400,
                f"Payments can't be recorded against a {invoice.type.replace('_', ' ')}; record a refund on account",
            )
        if expected != data.direction:
            raise HTTPException(400, f"A {invoice.type} can't take a payment '{data.direction}'")
        if data.amount > invoice.balance_due + 0.005:
            raise HTTPException(400, f"Amount exceeds the balance due ({invoice.balance_due:.2f})")
        party_id = invoice.party_id
    elif party_id is None:
        raise HTTPException(400, "Pick a party or an invoice")

    account = cash_bank_account(db, business, data.account_id, data.mode)
    payment = Payment(
        business_id=business.id,
        **{**data.model_dump(), "amount": r2(data.amount), "party_id": party_id, "account_id": account.id},
    )
    db.add(payment)
    if invoice:
        refresh_paid(db, invoice)
    record(db, business, "create", payment)
    return payment


def delete_payment(db: Session, business: Business, payment_id: int) -> None:
    require(business, "payments", FULL)
    payment = owned(db, Payment, payment_id, business, "Payment")
    ensure_open(business, payment.date)
    invoice = lock_invoice(db, business, payment.invoice_id) if payment.invoice_id else None
    record(db, business, "delete", payment, snapshot(payment))
    banklinks.unlink(db, "payment", payment.id)
    db.delete(payment)
    if invoice:
        refresh_paid(db, invoice)
