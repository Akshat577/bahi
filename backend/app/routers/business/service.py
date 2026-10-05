"""Business settings and the period lock."""

from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.db.models import Business
from app.routers.business.schemas import BusinessIn, InvoiceFormat
from app.shared.audit import record, snapshot
from app.shared.permissions import CAN_LOCK, WRITE, require


def update_settings(db: Session, business: Business, data: BusinessIn) -> Business:
    require(business, "settings", WRITE)
    before = snapshot(business)
    for k, v in data.model_dump().items():
        setattr(business, k, v)
    record(db, business, "update", business, before)
    return business


def set_lock(db: Session, business: Business, lock_date: date | None) -> Business:
    """Lock the books up to a date (None unlocks), typically after filing returns. Every change is audited."""
    if business.role not in CAN_LOCK:
        raise Forbidden("Only the owner or the CA can lock or unlock the books")
    before = snapshot(business)
    business.lock_date = lock_date
    record(db, business, "update", business, before)
    return business


def update_invoice_format(db: Session, business: Business, fmt: InvoiceFormat) -> Business:
    """Saved on its own (not with the other settings), so saving one form never resets the other."""
    require(business, "settings", WRITE)
    before = snapshot(business)
    business.invoice_format = fmt.model_dump()
    record(db, business, "update", business, before)
    return business
