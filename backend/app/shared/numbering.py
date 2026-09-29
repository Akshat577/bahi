from sqlalchemy.orm import Session

from app.db.models import Business


def lock_counters(db: Session, business: Business) -> None:
    """Take a row lock on the business before handing out the next document number.

    On PostgreSQL two simultaneous invoices (or journal entries) then get consecutive numbers instead of the
    same one. Pending changes are flushed first so the refresh can't discard them. SQLite serialises writes
    anyway and ignores FOR UPDATE.
    """
    db.flush()
    db.refresh(business, with_for_update=True)
