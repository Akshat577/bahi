"""Queries for payments."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Payment
from app.db.scoping import in_range


def search(
    db: Session,
    business_id: int,
    *,
    direction: str | None,
    party_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> list[Payment]:
    stmt = (
        select(Payment)
        .options(selectinload(Payment.party), selectinload(Payment.invoice), selectinload(Payment.account))
        .where(Payment.business_id == business_id, *in_range(Payment.date, date_from, date_to))
        .order_by(Payment.date.desc(), Payment.id.desc())
    )
    if direction:
        stmt = stmt.where(Payment.direction == direction)
    if party_id:
        stmt = stmt.where(Payment.party_id == party_id)
    return list(db.scalars(stmt))
