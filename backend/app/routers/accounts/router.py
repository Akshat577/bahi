from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.accounts import service
from app.routers.accounts.schemas import AccountIn, AccountOut
from app.shared.accounting import Books

router = APIRouter(prefix="/accounts", tags=["accounting"])


@router.get("", response_model=list[AccountOut])
def list_accounts(kind: str | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """All accounts with today's balance. `kind=cash_bank` returns only cash and bank accounts."""
    return service.list_accounts(db, business, kind)


@router.post("", response_model=AccountOut, status_code=201)
def create(data: AccountIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    account = service.create_account(db, business, data)
    db.commit()
    return service.to_out(account, {account.id: account.opening_balance})


@router.put("/{account_id}", response_model=AccountOut)
def update(account_id: int, data: AccountIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    account = service.update_account(db, business, account_id, data)
    db.commit()
    return service.to_out(account, Books(db, business).account_balances())


@router.delete("/{account_id}", status_code=204)
def delete(account_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.delete_account(db, business, account_id)
    db.commit()
    return Response(status_code=204)
