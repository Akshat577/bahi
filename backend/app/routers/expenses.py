from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, Business, Expense
from ..schemas import ExpenseIn, ExpenseOut
from ..security import get_business
from ..services import expenses as exp_svc
from ..services.accounting import cash_bank_account
from ..services.permissions import FULL, guard, require
from .common import in_range, owned, run_bulk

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
    expense = exp_svc.create_expense(db, business, data)
    db.commit()
    return expense


@router.put("/{expense_id}", response_model=ExpenseOut)
def update(expense_id: int, data: ExpenseIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    expense = exp_svc.update_expense(db, business, expense_id, data)
    db.commit()
    return expense


@router.delete("/{expense_id}", status_code=204)
def delete(expense_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    exp_svc.delete_expense(db, business, expense_id)
    db.commit()
    return Response(status_code=204)


class ExpenseBulkIn(BaseModel):
    ids: list[int]
    action: Literal["update", "delete"]
    category: str | None = None
    account_id: int | None = None  # paid from


@router.post("/bulk")
def bulk(data: ExpenseBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Recategorise, change the paid-from account, or delete many expenses. Same rules as one at a time."""
    if data.action == "delete":
        require(business, "expenses", FULL)
        return run_bulk(db, data.ids, lambda i: exp_svc.delete_expense(db, business, i))
    if not (data.category and data.category.strip()) and data.account_id is None:
        raise HTTPException(400, "Choose a new category or paid-from account")
    money = cash_bank_account(db, business, data.account_id, "bank") if data.account_id is not None else None

    def change(expense_id: int):
        e = owned(db, Expense, expense_id, business, "Expense")
        mode = e.mode
        if money is not None:  # keep the payment mode consistent with the account
            mode = "cash" if money.subtype == "cash" else ("bank" if mode == "cash" else mode)
        exp_svc.update_expense(
            db,
            business,
            expense_id,
            ExpenseIn(
                category=(data.category or e.category).strip(),
                date=e.date,
                amount=e.amount,
                mode=mode,
                account_id=money.id if money is not None else e.account_id,
                notes=e.notes,
            ),
        )

    return run_bulk(db, data.ids, change)
