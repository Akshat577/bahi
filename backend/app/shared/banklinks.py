from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import BankLine


def unlink(db: Session, match_type: str, match_id: int) -> None:
    """An entry a bank line was reconciled to is being deleted or changed: send the line back for review.

    Otherwise the line would stay "matched" to something that no longer exists or no longer agrees with it,
    and the reconciliation statement would quietly be wrong.
    """
    for line in db.scalars(select(BankLine).where(BankLine.match_type == match_type, BankLine.match_id == match_id)):
        line.status, line.match_type, line.match_id, line.booked_as = "unmatched", None, None, None
