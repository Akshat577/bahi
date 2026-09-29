"""Queries for expenses."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Account, Expense
from app.db.scoping import in_range


def search(
    db: Session, business_id: int, *, category: str | None, date_from: date | None, date_to: date | None
) -> list[Expense]:
    stmt = (
        select(Expense)
        .where(Expense.business_id == business_id, *in_range(Expense.date, date_from, date_to))
        .order_by(Expense.date.desc(), Expense.id.desc())
    )
    if category:
        stmt = stmt.where(Expense.category == category)
    return list(db.scalars(stmt))


def used_categories(db: Session, business_id: int) -> list[str]:
    return list(db.scalars(select(Expense.category).where(Expense.business_id == business_id).distinct()))


def expense_heads(db: Session, business_id: int) -> list[str]:
    """The user's own expense accounts (system ones aren't categories)."""
    return list(
        db.scalars(
            select(Account.name).where(
                Account.business_id == business_id, Account.type == "expense", Account.system_key.is_(None)
            )
        )
    )
