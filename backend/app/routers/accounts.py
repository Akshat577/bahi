from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, BankStatement, Business, Expense, JournalLine, Payment
from ..schemas import AccountIn, AccountOut
from ..security import get_business
from ..services.accounting import TYPE_ORDER, Books, money_balances
from ..services.audit import record, snapshot
from ..services.permissions import FULL, READ, WRITE, ensure_opening_editable, level, require
from .common import owned

router = APIRouter(prefix="/accounts", tags=["accounting"])


def _validate(data: AccountIn) -> None:
    if data.subtype and data.type != "asset":
        raise HTTPException(400, "Only asset accounts can be cash or bank accounts")


def _out(account: Account, balances: dict[int, float]) -> AccountOut:
    out = AccountOut.model_validate(account)
    out.balance = balances.get(account.id, 0)
    return out


def _name_taken(db: Session, business: Business, data: AccountIn, exclude_id: int | None = None) -> bool:
    stmt = select(Account.id).where(
        Account.business_id == business.id,
        Account.type == data.type,
        func.lower(Account.name) == data.name.strip().lower(),
    )
    if exclude_id:
        stmt = stmt.where(Account.id != exclude_id)
    return db.scalar(stmt) is not None


@router.get("", response_model=list[AccountOut])
def list_accounts(kind: str | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """All accounts with today's balance. `kind=cash_bank` returns only cash and bank accounts."""
    if kind == "cash_bank" and max(level(business, a) for a in ("payments", "expenses", "accounting")) >= READ:
        pass  # payment and expense forms need the list of cash/bank accounts
    else:
        require(business, "accounting", READ)
    if kind == "cash_bank":  # payment and expense forms: cheap totals instead of rebuilding the books
        rows = db.scalars(
            select(Account).where(Account.business_id == business.id, Account.subtype.in_(("cash", "bank")))
        ).all()
        balances = money_balances(db, business.id)
        rows = sorted(rows, key=lambda a: ({"cash": 0, "bank": 1}[a.subtype], a.system_key is None, a.name.lower()))
        return [_out(a, balances) for a in rows]
    books = Books(db, business)
    balances = books.account_balances()
    # Cash and bank first (cash before bank), then system accounts, then the user's own.
    accounts = sorted(
        books.accounts.values(),
        key=lambda a: (
            TYPE_ORDER[a.type],
            {"cash": 0, "bank": 1}.get(a.subtype, 2),
            a.system_key is None,
            a.name.lower(),
        ),
    )
    if kind == "cash_bank":
        accounts = [a for a in accounts if a.subtype in ("cash", "bank")]
    return [_out(a, balances) for a in accounts]


@router.post("", response_model=AccountOut, status_code=201)
def create(data: AccountIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", WRITE)
    ensure_opening_editable(business, 0, data.opening_balance)
    _validate(data)
    if _name_taken(db, business, data):
        raise HTTPException(409, f"An {data.type} account named {data.name} already exists")
    account = Account(business_id=business.id, **{**data.model_dump(), "name": data.name.strip()})
    db.add(account)
    record(db, business, "create", account)
    db.commit()
    return _out(account, {account.id: account.opening_balance})


@router.put("/{account_id}", response_model=AccountOut)
def update(account_id: int, data: AccountIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", WRITE)
    account = owned(db, Account, account_id, business, "Account")
    ensure_opening_editable(business, account.opening_balance, data.opening_balance)
    if account.is_system:
        # The books rely on what a system account is; only its name, opening balance and details can change.
        data = data.model_copy(update={"type": account.type, "subtype": account.subtype})
    _validate(data)
    if _name_taken(db, business, data, exclude_id=account.id):
        raise HTTPException(409, f"An {data.type} account named {data.name} already exists")
    before = snapshot(account)
    old_name = account.name
    for k, v in {**data.model_dump(), "name": data.name.strip()}.items():
        setattr(account, k, v)
    if account.type == "expense" and account.name != old_name:
        # Expenses find their account by category name, so carry them over to the new name.
        db.execute(
            sql_update(Expense)
            .where(Expense.business_id == business.id, func.lower(Expense.category) == old_name.lower())
            .values(category=account.name)
        )
    record(db, business, "update", account, before)
    db.commit()
    return _out(account, Books(db, business).account_balances())


@router.delete("/{account_id}", status_code=204)
def delete(account_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "accounting", FULL)
    account = owned(db, Account, account_id, business, "Account")
    if account.is_system:
        raise HTTPException(400, "System accounts can't be deleted")
    used = (
        db.scalar(select(JournalLine.id).where(JournalLine.account_id == account.id).limit(1))
        or db.scalar(select(Payment.id).where(Payment.account_id == account.id).limit(1))
        or db.scalar(select(Expense.id).where(Expense.account_id == account.id).limit(1))
        or db.scalar(select(BankStatement.id).where(BankStatement.account_id == account.id).limit(1))
        or (
            account.type == "expense"
            and db.scalar(
                select(Expense.id)
                .where(Expense.business_id == business.id, func.lower(Expense.category) == account.name.lower())
                .limit(1)
            )
        )
    )
    if used:
        raise HTTPException(409, "This account has transactions, so it can't be deleted")
    ensure_opening_editable(business, account.opening_balance, 0)
    record(db, business, "delete", account, snapshot(account))
    db.delete(account)
    db.commit()
    return Response(status_code=204)
