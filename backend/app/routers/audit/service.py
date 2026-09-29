"""Reading the audit log. (Writing it is shared: app/shared/audit.py.)"""

from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models import Account, Business, Expense, Invoice, Item, JournalEntry, Party, Payment
from app.routers.audit import repository
from app.routers.audit.schemas import AuditOut, AuditPage

# Which table each entry type lives in, to tell the UI whether the record still exists.
MODELS = {
    "party": Party,
    "item": Item,
    "payment": Payment,
    "expense": Expense,
    "sale": Invoice,
    "purchase": Invoice,
    "estimate": Invoice,
    "credit_note": Invoice,
    "debit_note": Invoice,
    "account": Account,
    "journal": JournalEntry,
}


def _utc_naive(dt: datetime | None) -> datetime | None:
    """Entries are stored as naive UTC."""
    return dt.astimezone(UTC).replace(tzinfo=None) if dt and dt.tzinfo else dt


def list_entries(
    db: Session,
    business: Business,
    *,
    entity_type: str | None,
    entity_id: int | None,
    action: str | None,
    q: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    offset: int,
) -> AuditPage:
    rows, total = repository.page(
        db,
        business.id,
        entity_types=entity_type.split(",") if entity_type else None,
        entity_id=entity_id,
        action=action,
        q=q,
        since=_utc_naive(since),
        until=_utc_naive(until),
        limit=limit,
        offset=offset,
    )
    # Tell the UI which records still exist, so it only links to ones that open.
    wanted: dict[type, set[int]] = defaultdict(set)
    for r in rows:
        if r.entity_type in MODELS:
            wanted[MODELS[r.entity_type]].add(r.entity_id)
    alive = {model: repository.existing_ids(db, model, business.id, ids) for model, ids in wanted.items()}
    items = []
    for r in rows:
        out = AuditOut.model_validate(r)
        model = MODELS.get(r.entity_type)
        out.exists = r.entity_id in alive.get(model, set()) if model else True
        items.append(out)
    return AuditPage(items=items, total=total)
