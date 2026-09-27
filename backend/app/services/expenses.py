"""Expenses. Checks, audit, flush; the caller commits."""

from sqlalchemy.orm import Session

from ..models import Business, Expense
from ..schemas import ExpenseIn
from . import banklinks
from .accounting import cash_bank_account, expense_account
from .audit import record, snapshot
from .gst import r2
from .ownership import owned
from .permissions import FULL, WRITE, ensure_open, require


def create_expense(db: Session, business: Business, data: ExpenseIn) -> Expense:
    require(business, "expenses", WRITE)
    ensure_open(business, data.date)
    expense_account(db, business, data.category)
    account = cash_bank_account(db, business, data.account_id, data.mode)
    expense = Expense(
        business_id=business.id, **{**data.model_dump(), "amount": r2(data.amount), "account_id": account.id}
    )
    db.add(expense)
    record(db, business, "create", expense)
    return expense


def update_expense(db: Session, business: Business, expense_id: int, data: ExpenseIn) -> Expense:
    require(business, "expenses", WRITE)
    expense = owned(db, Expense, expense_id, business, "Expense")
    ensure_open(business, expense.date, data.date)
    before = snapshot(expense)
    expense_account(db, business, data.category)
    account = cash_bank_account(db, business, data.account_id, data.mode)
    if r2(data.amount) != expense.amount or account.id != expense.account_id or data.date != expense.date:
        banklinks.unlink(db, "expense", expense.id)  # no longer the transaction the bank line was matched to
    for k, v in data.model_dump(exclude={"account_id"}).items():
        setattr(expense, k, v)
    expense.amount = r2(data.amount)
    expense.account = account
    record(db, business, "update", expense, before)
    return expense


def delete_expense(db: Session, business: Business, expense_id: int) -> None:
    require(business, "expenses", FULL)
    expense = owned(db, Expense, expense_id, business, "Expense")
    ensure_open(business, expense.date)
    record(db, business, "delete", expense, snapshot(expense))
    banklinks.unlink(db, "expense", expense.id)
    db.delete(expense)
