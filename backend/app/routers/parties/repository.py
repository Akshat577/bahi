"""Queries for parties and their statements."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Invoice, JournalEntry, JournalLine, Party, Payment


def search(db: Session, business_id: int, q: str | None, party_type: str | None) -> list[Party]:
    stmt = select(Party).where(Party.business_id == business_id).order_by(Party.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Party.name.ilike(like) | Party.phone.ilike(like) | Party.gstin.ilike(like))
    if party_type:
        stmt = stmt.where(Party.party_type == party_type)
    return list(db.scalars(stmt))


def has_transactions(db: Session, party_id: int) -> bool:
    return bool(
        db.scalar(select(Invoice.id).where(Invoice.party_id == party_id).limit(1))
        or db.scalar(select(Payment.id).where(Payment.party_id == party_id).limit(1))
        or db.scalar(select(JournalLine.id).where(JournalLine.party_id == party_id).limit(1))
    )


def documents(db: Session, party_id: int) -> list[Invoice]:
    """Invoices, bills and notes (not estimates: they move no money)."""
    return list(db.scalars(select(Invoice).where(Invoice.party_id == party_id, Invoice.type != "estimate")))


def payments(db: Session, party_id: int) -> list[Payment]:
    return list(db.scalars(select(Payment).where(Payment.party_id == party_id)))


def journal_lines(db: Session, party_id: int) -> list[JournalLine]:
    return list(db.scalars(select(JournalLine).join(JournalEntry).where(JournalLine.party_id == party_id)))
