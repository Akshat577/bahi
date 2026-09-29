"""Queries for bank statements and their lines."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import BankLine, BankStatement


def fingerprints(db: Session, account_id: int) -> set[str]:
    """Every line already imported for the account, to skip rows seen before."""
    return set(db.scalars(select(BankLine.fingerprint).where(BankLine.account_id == account_id)))


def statements(db: Session, business_id: int, account_id: int | None) -> list[BankStatement]:
    stmt = select(BankStatement).where(BankStatement.business_id == business_id).order_by(BankStatement.id.desc())
    if account_id:
        stmt = stmt.where(BankStatement.account_id == account_id)
    return list(db.scalars(stmt))


def lines(db: Session, business_id: int, account_id: int, status: str | None) -> list[BankLine]:
    stmt = select(BankLine).where(BankLine.business_id == business_id, BankLine.account_id == account_id)
    if status:
        stmt = stmt.where(BankLine.status == status)
    return list(db.scalars(stmt.order_by(BankLine.date.desc(), BankLine.id.desc())))


def status_counts(db: Session, business_id: int, account_id: int) -> dict[str, int]:
    return dict(
        db.execute(
            select(BankLine.status, func.count())
            .where(BankLine.account_id == account_id, BankLine.business_id == business_id)
            .group_by(BankLine.status)
        ).all()
    )


def unmatched(db: Session, business_id: int, account_id: int) -> list[BankLine]:
    return list(
        db.scalars(
            select(BankLine).where(
                BankLine.business_id == business_id, BankLine.account_id == account_id, BankLine.status == "unmatched"
            )
        )
    )
