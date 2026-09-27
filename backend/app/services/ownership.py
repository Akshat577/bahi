from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Business


def owned(db: Session, model, obj_id: int | None, business: Business, label: str | None = None):
    """Fetch a row that belongs to this business, or 404. Returns None when obj_id is None.

    Every id that arrives in a request goes through here: it is what keeps one business's data out of another's.
    """
    if obj_id is None:
        return None
    obj = db.get(model, obj_id)
    if obj is None or obj.business_id != business.id:
        raise HTTPException(404, f"{label or model.__name__} not found")
    return obj
