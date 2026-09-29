"""Queries for the audit log."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog


def page(
    db: Session,
    business_id: int,
    *,
    entity_types: list[str] | None,
    entity_id: int | None,
    action: str | None,
    q: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[AuditLog], int]:
    """One page of entries, newest first, and how many match in total."""
    conds = [AuditLog.business_id == business_id]
    if entity_types:
        conds.append(AuditLog.entity_type.in_(entity_types))
    if entity_id is not None:
        conds.append(AuditLog.entity_id == entity_id)
    if action:
        conds.append(AuditLog.action == action)
    if q:
        conds.append(AuditLog.label.ilike(f"%{q}%") | AuditLog.user_name.ilike(f"%{q}%"))
    if since:
        conds.append(AuditLog.created_at >= since)
    if until:
        conds.append(AuditLog.created_at < until)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conds))
    rows = db.scalars(
        select(AuditLog)
        .where(*conds)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def existing_ids(db: Session, model, business_id: int, ids: set[int]) -> set[int]:
    return set(db.scalars(select(model.id).where(model.business_id == business_id, model.id.in_(ids))))
