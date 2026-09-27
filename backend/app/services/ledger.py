from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Invoice, Payment


def party_balances(db: Session, business_id: int) -> dict[int, float]:
    """Net movement per party, excluding opening balance. Positive means the party owes us."""
    bal: dict[int, float] = defaultdict(float)

    invoice_rows = db.execute(
        select(Invoice.party_id, Invoice.type, func.sum(Invoice.total))
        .where(Invoice.business_id == business_id, Invoice.party_id.is_not(None), Invoice.type != "estimate")
        .group_by(Invoice.party_id, Invoice.type)
    )
    for party_id, kind, total in invoice_rows:
        bal[party_id] += total if kind == "sale" else -total

    payment_rows = db.execute(
        select(Payment.party_id, Payment.direction, func.sum(Payment.amount))
        .where(Payment.business_id == business_id, Payment.party_id.is_not(None))
        .group_by(Payment.party_id, Payment.direction)
    )
    for party_id, direction, amount in payment_rows:
        bal[party_id] += -amount if direction == "in" else amount

    return {k: round(v, 2) for k, v in bal.items()}
