"""Queries behind the CA's client overview. Cheap aggregates: they run for every client on one page."""

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import AuditLog, BankLine, GstrImport, Invoice, Membership, Party


def ca_memberships(db: Session, user_id: int) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .options(selectinload(Membership.business))
            .where(Membership.user_id == user_id, Membership.role == "ca")
        )
    )


def party_openings(db: Session, business_id: int) -> list[tuple[int, float]]:
    return list(db.execute(select(Party.id, Party.opening_balance).where(Party.business_id == business_id)))


def overdue_sales(db: Session, business_id: int, today: date) -> list[Invoice]:
    return list(
        db.scalars(
            select(Invoice)
            .options(selectinload(Invoice.adjustments))
            .where(
                Invoice.business_id == business_id,
                Invoice.type == "sale",
                Invoice.due_date < today,
                Invoice.amount_paid < Invoice.total,
            )
        )
    )


def unmatched_bank_lines(db: Session, business_id: int) -> int:
    return db.scalar(select(func.count()).where(BankLine.business_id == business_id, BankLine.status == "unmatched"))


def gstr1_documents(db: Session, business_id: int, first: date, last: date) -> int:
    return db.scalar(
        select(func.count()).where(
            Invoice.business_id == business_id,
            Invoice.type.in_(("sale", "credit_note")),
            Invoice.date.between(first, last),
        )
    )


def gstr2b_uploaded(db: Session, business_id: int, period: str) -> bool:
    return db.scalar(select(func.count()).where(GstrImport.business_id == business_id, GstrImport.period == period)) > 0


def last_activity(db: Session, business_id: int) -> datetime | None:
    return db.scalar(select(func.max(AuditLog.created_at)).where(AuditLog.business_id == business_id))


def member_count(db: Session, business_id: int) -> int:
    return db.scalar(select(func.count()).where(Membership.business_id == business_id))
