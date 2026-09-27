from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business
from ..security import get_business
from ..services import gstin_lookup
from ..services.permissions import WRITE, require
from ..services.ratelimit import GSTIN_LOOKUP

router = APIRouter(prefix="/gstin", tags=["masters"])


@router.get("/status")
def status():
    return {"live": gstin_lookup.live()}


@router.get("/{gstin}")
def lookup(
    gstin: str, refresh: bool = False, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    # Lookups spend paid credits, so only roles that create parties (or edit settings) may run them.
    require(business, "masters", WRITE)
    GSTIN_LOOKUP.hit(f"business:{business.id}")
    return gstin_lookup.lookup(db, business, gstin, refresh)
