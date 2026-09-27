from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business
from ..schemas import BusinessIn, BusinessOut
from ..security import get_business
from ..services.audit import record, snapshot
from ..services.permissions import CAN_LOCK, WRITE, require

router = APIRouter(prefix="/business", tags=["business"])


@router.get("", response_model=BusinessOut)
def get(business: Business = Depends(get_business)):
    return business


@router.put("", response_model=BusinessOut)
def update(data: BusinessIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "settings", WRITE)
    before = snapshot(business)
    for k, v in data.model_dump().items():
        setattr(business, k, v)
    record(db, business, "update", business, before)
    db.commit()
    return business


class LockIn(BaseModel):
    lock_date: date | None  # None unlocks


@router.put("/lock", response_model=BusinessOut)
def set_lock(data: LockIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Lock the books up to a date, typically after filing returns. Every lock and unlock is audited."""
    if business.role not in CAN_LOCK:
        raise HTTPException(403, "Only the owner or the CA can lock or unlock the books")
    before = snapshot(business)
    business.lock_date = data.lock_date
    record(db, business, "update", business, before)
    db.commit()
    return business
