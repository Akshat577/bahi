from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.gstin import service as gstin_lookup

router = APIRouter(prefix="/gstin", tags=["masters"])


@router.get("/status")
def status():
    return {"live": gstin_lookup.live()}


@router.get("/{gstin}")
def lookup(
    gstin: str, refresh: bool = False, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    result = gstin_lookup.lookup_for_user(db, business, gstin, refresh)
    db.commit()  # the lookup is cached
    return result
