from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Business  # noqa: F401
from ..services.ownership import owned  # noqa: F401  (re-exported for routers)


def in_range(column, date_from: date | None, date_to: date | None):
    conds = []
    if date_from:
        conds.append(column >= date_from)
    if date_to:
        conds.append(column <= date_to)
    return conds


def run_bulk(db: Session, ids: list[int], action) -> dict:
    """Apply `action(id)` to each id, saving each one on its own: an item either fully happens or not at all,
    and one failure doesn't stop the rest. Failures come back with the reason."""
    from pydantic import ValidationError
    from sqlalchemy.exc import IntegrityError

    results = []
    for obj_id in dict.fromkeys(ids):  # de-duplicate, keep order
        try:
            action(obj_id)
            db.commit()
            results.append({"id": obj_id, "ok": True})
        except HTTPException as e:
            db.rollback()
            results.append({"id": obj_id, "ok": False, "error": e.detail})
        except ValidationError as e:
            db.rollback()
            results.append({"id": obj_id, "ok": False, "error": e.errors()[0].get("msg", "Invalid value")})
        except IntegrityError:
            db.rollback()
            results.append(
                {"id": obj_id, "ok": False, "error": "Conflicts with another change made at the same time; try again"}
            )
    return {"results": results, "done": sum(r["ok"] for r in results)}
