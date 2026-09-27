from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Business


def owned(db: Session, model, obj_id: int | None, business: Business, label: str | None = None):
    """Fetch a row that belongs to this business, or 404. Returns None when obj_id is None."""
    if obj_id is None:
        return None
    obj = db.get(model, obj_id)
    if obj is None or obj.business_id != business.id:
        raise HTTPException(404, f"{label or model.__name__} not found")
    return obj


def in_range(column, date_from: date | None, date_to: date | None):
    conds = []
    if date_from:
        conds.append(column >= date_from)
    if date_to:
        conds.append(column <= date_to)
    return conds
