"""Queries for invoices, bills, estimates and notes."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Invoice, Party
from app.db.scoping import in_range


def search(
    db: Session,
    business_id: int,
    *,
    types: list[str],
    type: str | None,
    party_id: int | None,
    q: str | None,
    date_from: date | None,
    date_to: date | None,
) -> list[Invoice]:
    """Newest first, with party and linked notes loaded for the list view."""
    stmt = (
        select(Invoice)
        .options(selectinload(Invoice.party), selectinload(Invoice.adjustments), selectinload(Invoice.against))
        .where(Invoice.business_id == business_id, Invoice.type.in_(types), *in_range(Invoice.date, date_from, date_to))
        .order_by(Invoice.date.desc(), Invoice.id.desc())
    )
    if type:
        stmt = stmt.where(Invoice.type == type)
    if party_id:
        stmt = stmt.where(Invoice.party_id == party_id)
    if q:
        stmt = stmt.outerjoin(Party).where(Invoice.number.ilike(f"%{q}%") | Party.name.ilike(f"%{q}%"))
    return list(db.scalars(stmt))
