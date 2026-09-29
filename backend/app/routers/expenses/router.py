from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.common import run_bulk
from app.routers.expenses import service as exp_svc
from app.routers.expenses.schemas import ExpenseIn, ExpenseOut
from app.shared.permissions import FULL, guard, require

router = APIRouter(prefix="/expenses", dependencies=[guard("expenses")], tags=["expenses"])


@router.get("", response_model=list[ExpenseOut])
def list_expenses(
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return exp_svc.list_expenses(db, business, category=category, date_from=date_from, date_to=date_to)


@router.get("/categories", response_model=list[str])
def categories(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return exp_svc.categories(db, business)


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
    money = exp_svc.bulk_target(db, business, data.category, data.account_id)
    return run_bulk(db, data.ids, lambda i: exp_svc.apply_bulk_change(db, business, i, data.category, money))
