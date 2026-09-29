"""Expenses. Checks, audit, flush; the caller commits."""

from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.db.models import Business, Expense
from app.db.scoping import owned
from app.routers.expenses import repository
from app.routers.expenses.schemas import ExpenseIn
from app.shared import banklinks
from app.shared.accounting import cash_bank_account, expense_account
from app.shared.audit import record, snapshot
from app.shared.gst import r2
from app.shared.permissions import FULL, WRITE, ensure_open, require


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


DEFAULT_CATEGORIES = ["Rent", "Salary", "Electricity", "Transport", "Office supplies", "Internet & phone", "Repairs"]


def list_expenses(
    db: Session, business: Business, *, category: str | None, date_from: date | None, date_to: date | None
) -> list[Expense]:
    return repository.search(db, business.id, category=category, date_from=date_from, date_to=date_to)


def categories(db: Session, business: Business) -> list[str]:
    """The usual heads, plus every category used so far and the user's own expense accounts."""
    used = repository.used_categories(db, business.id)
    heads = repository.expense_heads(db, business.id)
    return sorted(set(DEFAULT_CATEGORIES) | set(used) | set(heads), key=str.lower)


def bulk_target(db: Session, business: Business, category: str | None, account_id: int | None):
    """Check a bulk change asks for something, and resolve the paid-from account once for all rows."""
    if not (category and category.strip()) and account_id is None:
        raise BadRequest("Choose a new category or paid-from account")
    return cash_bank_account(db, business, account_id, "bank") if account_id is not None else None


def apply_bulk_change(db: Session, business: Business, expense_id: int, category: str | None, money) -> Expense:
    e = owned(db, Expense, expense_id, business, "Expense")
    mode = e.mode
    if money is not None:  # keep the payment mode consistent with the account
        mode = "cash" if money.subtype == "cash" else ("bank" if mode == "cash" else mode)
    return update_expense(
        db,
        business,
        expense_id,
        ExpenseIn(
            category=(category or e.category).strip(),
            date=e.date,
            amount=e.amount,
            mode=mode,
            account_id=money.id if money is not None else e.account_id,
            notes=e.notes,
        ),
    )
