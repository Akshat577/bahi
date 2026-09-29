from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.reports import service
from app.shared.permissions import guard

router = APIRouter(prefix="/reports", dependencies=[guard("reports")], tags=["reports"])
# The dashboard is everyone's home page, so it isn't behind the reports permission.
public = APIRouter(prefix="/reports", tags=["reports"])


@public.get("/dashboard")
def dashboard(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.dashboard(db, business)


@router.get("/gst")
def gst_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.gst_summary(db, business, date_from, date_to)


@router.get("/pnl")
def profit_and_loss(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.books(db, business).profit_and_loss(date_from, date_to)


@router.get("/balance-sheet")
def balance_sheet(as_of: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.books(db, business).balance_sheet(as_of or date.today())


@router.get("/trial-balance")
def trial_balance(as_of: date | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.books(db, business).trial_balance(as_of or date.today())


@router.get("/cash-bank")
def cash_and_bank(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.books(db, business).cash_and_bank(date_from, date_to)


@router.get("/day-book")
def day_book(
    date_from: date | None = None,
    date_to: date | None = None,
    kind: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.books(db, business).day_book(date_from, date_to, kind)


@router.get("/ledger/{account_id}")
def ledger(
    account_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return service.account_ledger(db, business, account_id, date_from, date_to)


@router.get("/stock")
def stock_summary(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.stock_summary(db, business)


@router.get("/aging")
def aging(kind: str = "receivable", business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Open balances by how long they're overdue, per party."""
    return service.aging(db, business, kind)
