"""Queries for journal vouchers."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import JournalEntry, JournalLine
from app.db.scoping import in_range


def search(db: Session, business_id: int, *, date_from: date | None, date_to: date | None) -> list[JournalEntry]:
    return list(
        db.scalars(
            select(JournalEntry)
            .options(
                selectinload(JournalEntry.lines).selectinload(JournalLine.account),
                selectinload(JournalEntry.lines).selectinload(JournalLine.party),
            )
            .where(JournalEntry.business_id == business_id, *in_range(JournalEntry.date, date_from, date_to))
            .order_by(JournalEntry.date.desc(), JournalEntry.id.desc())
        )
    )
