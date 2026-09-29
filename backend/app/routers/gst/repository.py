"""Queries for GST returns."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import GstrImport, Party


def imports(db: Session, business_id: int) -> list[GstrImport]:
    return list(
        db.scalars(select(GstrImport).where(GstrImport.business_id == business_id).order_by(GstrImport.id.desc()))
    )


def supplier_by_gstin(db: Session, business_id: int, gstin: str) -> Party | None:
    return db.scalar(select(Party).where(Party.business_id == business_id, Party.gstin == gstin))
