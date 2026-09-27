from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business
from ..schemas import BusinessIn, BusinessOut
from ..security import get_business
from ..services.audit import record, snapshot

router = APIRouter(prefix="/business", tags=["business"])


@router.get("", response_model=BusinessOut)
def get(business: Business = Depends(get_business)):
    return business


@router.put("", response_model=BusinessOut)
def update(data: BusinessIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    before = snapshot(business)
    for k, v in data.model_dump().items():
        setattr(business, k, v)
    record(db, business, "update", business, before)
    db.commit()
    return business
