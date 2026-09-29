"""Query helpers that keep every read inside one business.

Every id that arrives in a request is loaded through `owned()`, which reports a row from another business as
not found (a "forbidden" would confirm the id exists). `in_range()` is the date filter every list shares.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.db.models import Business


def owned(db: Session, model, obj_id: int | None, business: Business, label: str | None = None):
    """Fetch a row that belongs to this business, or 404. Returns None when obj_id is None.

    Every id that arrives in a request goes through here: it is what keeps one business's data out of another's.
    """
    if obj_id is None:
        return None
    obj = db.get(model, obj_id)
    if obj is None or obj.business_id != business.id:
        raise NotFound(f"{label or model.__name__} not found")
    return obj


def in_range(column, date_from: date | None, date_to: date | None) -> list:
    """Conditions for `date_from <= column <= date_to`, either end optional."""
    conds = []
    if date_from:
        conds.append(column >= date_from)
    if date_to:
        conds.append(column <= date_to)
    return conds
