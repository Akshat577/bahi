"""Queries for items."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Item


def search(db: Session, business_id: int, q: str | None) -> list[Item]:
    stmt = select(Item).where(Item.business_id == business_id).order_by(Item.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Item.name.ilike(like) | Item.code.ilike(like) | Item.hsn.ilike(like))
    return list(db.scalars(stmt))
