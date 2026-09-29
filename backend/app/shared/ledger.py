from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Invoice, JournalEntry, JournalLine, Payment


def party_balances(db: Session, business_id: int) -> dict[int, float]:
    """Net movement per party, excluding opening balance. Positive means the party owes us."""
    bal: dict[int, float] = defaultdict(float)

    invoice_rows = db.execute(
        select(Invoice.party_id, Invoice.type, func.sum(Invoice.total))
        .where(Invoice.business_id == business_id, Invoice.party_id.is_not(None), Invoice.type != "estimate")
        .group_by(Invoice.party_id, Invoice.type)
    )
    sign = {"sale": 1, "debit_note": 1, "purchase": -1, "credit_note": -1}
    for party_id, kind, total in invoice_rows:
        bal[party_id] += sign[kind] * total

    payment_rows = db.execute(
        select(Payment.party_id, Payment.direction, func.sum(Payment.amount))
        .where(Payment.business_id == business_id, Payment.party_id.is_not(None))
        .group_by(Payment.party_id, Payment.direction)
    )
    for party_id, direction, amount in payment_rows:
        bal[party_id] += -amount if direction == "in" else amount

    journal_rows = db.execute(
        select(JournalLine.party_id, func.sum(JournalLine.debit - JournalLine.credit))
        .join(JournalEntry)
        .where(JournalEntry.business_id == business_id, JournalLine.party_id.is_not(None))
        .group_by(JournalLine.party_id)
    )
    for party_id, net in journal_rows:
        bal[party_id] += net

    return {k: round(v, 2) for k, v in bal.items()}
