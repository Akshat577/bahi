from collections import defaultdict
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, AuditLog, Business, Expense, Invoice, Item, JournalEntry, Party, Payment
from ..schemas import AuditOut, AuditPage
from ..security import get_business
from ..services.permissions import guard

router = APIRouter(prefix="/audit", dependencies=[guard("audit")], tags=["audit"])

_MODELS = {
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


def _utc_naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


@router.get("", response_model=AuditPage)
def list_audit(
    entity_type: str | None = Query(None, description="One type, or several separated by commas"),
    entity_id: int | None = None,
    action: str | None = None,
    q: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    conds = [AuditLog.business_id == business.id]
    if entity_type:
        conds.append(AuditLog.entity_type.in_(entity_type.split(",")))
    if entity_id is not None:
        conds.append(AuditLog.entity_id == entity_id)
    if action:
        conds.append(AuditLog.action == action)
    if q:
        conds.append(AuditLog.label.ilike(f"%{q}%") | AuditLog.user_name.ilike(f"%{q}%"))
    if since:
        conds.append(AuditLog.created_at >= _utc_naive(since))
    if until:
        conds.append(AuditLog.created_at < _utc_naive(until))

    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conds))
    rows = db.scalars(
        select(AuditLog)
        .where(*conds)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    # Tell the UI which records still exist, so it only links to ones that open.
    wanted: dict[type, set[int]] = defaultdict(set)
    for r in rows:
        if r.entity_type in _MODELS:
            wanted[_MODELS[r.entity_type]].add(r.entity_id)
    alive: dict[type, set[int]] = {
        model: set(db.scalars(select(model.id).where(model.business_id == business.id, model.id.in_(ids))))
        for model, ids in wanted.items()
    }

    items = []
    for r in rows:
        out = AuditOut.model_validate(r)
        model = _MODELS.get(r.entity_type)
        out.exists = r.entity_id in alive.get(model, set()) if model else True
        items.append(out)
    return AuditPage(items=items, total=total)
