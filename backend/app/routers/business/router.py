from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.business import service
from app.routers.business.schemas import BusinessIn, BusinessOut, InvoiceFormat

router = APIRouter(prefix="/business", tags=["business"])


@router.get("", response_model=BusinessOut)
def get(business: Business = Depends(get_business)):
    return business


@router.put("", response_model=BusinessOut)
def update(data: BusinessIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.update_settings(db, business, data)
    db.commit()
    return business


class LockIn(BaseModel):
    lock_date: date | None  # None unlocks


@router.put("/lock", response_model=BusinessOut)
def set_lock(data: LockIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Lock the books up to a date, typically after filing returns. Every lock and unlock is audited."""
    service.set_lock(db, business, data.lock_date)
    db.commit()
    return business


@router.put("/invoice-format", response_model=BusinessOut)
def set_invoice_format(data: InvoiceFormat, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Layout, colours, logo and what to show on printed invoices."""
    service.update_invoice_format(db, business, data)
    db.commit()
    return business
