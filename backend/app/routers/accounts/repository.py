"""Queries for the chart of accounts."""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import Account, BankStatement, Expense, JournalLine, Payment


def money_accounts(db: Session, business_id: int) -> list[Account]:
    return list(
        db.scalars(select(Account).where(Account.business_id == business_id, Account.subtype.in_(("cash", "bank"))))
    )


def name_taken(db: Session, business_id: int, type_: str, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(Account.id).where(
        Account.business_id == business_id, Account.type == type_, func.lower(Account.name) == name.strip().lower()
    )
    if exclude_id:
        stmt = stmt.where(Account.id != exclude_id)
    return db.scalar(stmt) is not None


def rename_expense_category(db: Session, business_id: int, old: str, new: str) -> None:
    """Expenses find their account by category name, so carry them over to a renamed account."""
    db.execute(
        update(Expense)
        .where(Expense.business_id == business_id, func.lower(Expense.category) == old.lower())
        .values(category=new)
    )


def is_used(db: Session, account: Account) -> bool:
    """Whether anything posts to this account: journal lines, payments, expenses or bank statements."""
    return bool(
        db.scalar(select(JournalLine.id).where(JournalLine.account_id == account.id).limit(1))
        or db.scalar(select(Payment.id).where(Payment.account_id == account.id).limit(1))
        or db.scalar(select(Expense.id).where(Expense.account_id == account.id).limit(1))
        or db.scalar(select(BankStatement.id).where(BankStatement.account_id == account.id).limit(1))
        or (
            account.type == "expense"
            and db.scalar(
                select(Expense.id)
                .where(Expense.business_id == account.business_id, func.lower(Expense.category) == account.name.lower())
                .limit(1)
            )
        )
    )
