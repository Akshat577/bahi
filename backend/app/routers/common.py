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


def run_bulk(db: Session, ids: list[int], action) -> dict:
    """Apply `action(id)` to each id. Each succeeds or fails on its own; failures come back with the reason."""
    from pydantic import ValidationError

    results = []
    for obj_id in dict.fromkeys(ids):  # de-duplicate, keep order
        try:
            action(obj_id)
            results.append({"id": obj_id, "ok": True})
        except HTTPException as e:
            db.rollback()
            results.append({"id": obj_id, "ok": False, "error": e.detail})
        except ValidationError as e:
            db.rollback()
            results.append({"id": obj_id, "ok": False, "error": e.errors()[0].get("msg", "Invalid value")})
    return {"results": results, "done": sum(r["ok"] for r in results)}
