from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, Business, Expense
from ..schemas import ExpenseIn, ExpenseOut
from ..security import get_business
from ..services.permissions import ensure_open, ensure_opening_editable, guard
from ..services.accounting import cash_bank_account, expense_account
from ..services.audit import record, snapshot
from .common import in_range, owned

router = APIRouter(prefix="/expenses", dependencies=[guard("expenses")], tags=["expenses"])

DEFAULT_CATEGORIES = ["Rent", "Salary", "Electricity", "Transport", "Office supplies", "Internet & phone", "Repairs"]


@router.get("", response_model=list[ExpenseOut])
def list_expenses(
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Expense)
        .where(Expense.business_id == business.id, *in_range(Expense.date, date_from, date_to))
        .order_by(Expense.date.desc(), Expense.id.desc())
    )
    if category:
        stmt = stmt.where(Expense.category == category)
    return db.scalars(stmt).all()


@router.get("/categories", response_model=list[str])
def categories(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    used = db.scalars(select(Expense.category).where(Expense.business_id == business.id).distinct()).all()
    heads = db.scalars(
        select(Account.name).where(
            Account.business_id == business.id, Account.type == "expense", Account.system_key.is_(None)
        )
    ).all()
    return sorted(set(DEFAULT_CATEGORIES) | set(used) | set(heads), key=str.lower)


@router.post("", response_model=ExpenseOut, status_code=201)
def create(data: ExpenseIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    ensure_open(business, data.date)
    expense_account(db, business, data.category)
    account = cash_bank_account(db, business, data.account_id, data.mode)
    expense = Expense(business_id=business.id, **{**data.model_dump(), "account_id": account.id})
    db.add(expense)
    record(db, business, "create", expense)
    db.commit()
    return expense


@router.put("/{expense_id}", response_model=ExpenseOut)
def update(
    expense_id: int, data: ExpenseIn, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    expense = owned(db, Expense, expense_id, business, "Expense")
    ensure_open(business, expense.date, data.date)
    before = snapshot(expense)
    expense_account(db, business, data.category)
    account = cash_bank_account(db, business, data.account_id, data.mode)
    for k, v in data.model_dump(exclude={"account_id"}).items():
        setattr(expense, k, v)
    expense.account = account
    record(db, business, "update", expense, before)
    db.commit()
    return expense


@router.delete("/{expense_id}", status_code=204)
def delete(expense_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    expense = owned(db, Expense, expense_id, business, "Expense")
    ensure_open(business, expense.date)
    record(db, business, "delete", expense, snapshot(expense))
    db.delete(expense)
    db.commit()
    return Response(status_code=204)
