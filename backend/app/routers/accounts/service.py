"""Chart of accounts: list with balances, create, change, remove."""

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict
from app.db.models import Account, Business
from app.db.scoping import owned
from app.routers.accounts import repository
from app.routers.accounts.schemas import AccountIn, AccountOut
from app.shared.accounting import TYPE_ORDER, Books, money_balances
from app.shared.audit import record, snapshot
from app.shared.permissions import FULL, READ, WRITE, ensure_opening_editable, level, require

MONEY_ORDER = {"cash": 0, "bank": 1}


def to_out(account: Account, balances: dict[int, float]) -> AccountOut:
    out = AccountOut.model_validate(account)
    out.balance = balances.get(account.id, 0)
    return out


def _validate(data: AccountIn) -> None:
    if data.subtype and data.type != "asset":
        raise BadRequest("Only asset accounts can be cash or bank accounts")


def list_accounts(db: Session, business: Business, kind: str | None) -> list[AccountOut]:
    """All accounts with today's balance. `kind="cash_bank"`: only cash and bank accounts."""
    if kind == "cash_bank":
        # Payment and expense forms need this list, so those roles may read it; and it uses cheap SQL totals
        # instead of rebuilding the whole books.
        if max(level(business, a) for a in ("payments", "expenses", "accounting")) < READ:
            require(business, "accounting", READ)
        balances = money_balances(db, business.id)
        rows = sorted(
            repository.money_accounts(db, business.id),
            key=lambda a: (MONEY_ORDER[a.subtype], a.system_key is None, a.name.lower()),
        )
        return [to_out(a, balances) for a in rows]
    require(business, "accounting", READ)
    books = Books(db, business)
    balances = books.account_balances()
    # By type; cash and bank first (cash before bank); then system accounts, then the user's own.
    accounts = sorted(
        books.accounts.values(),
        key=lambda a: (TYPE_ORDER[a.type], MONEY_ORDER.get(a.subtype, 2), a.system_key is None, a.name.lower()),
    )
    return [to_out(a, balances) for a in accounts]


def create_account(db: Session, business: Business, data: AccountIn) -> Account:
    require(business, "accounting", WRITE)
    ensure_opening_editable(business, 0, data.opening_balance)
    _validate(data)
    if repository.name_taken(db, business.id, data.type, data.name):
        raise Conflict(f"An {data.type} account named {data.name} already exists")
    account = Account(business_id=business.id, **{**data.model_dump(), "name": data.name.strip()})
    db.add(account)
    record(db, business, "create", account)
    db.flush()
    return account


def update_account(db: Session, business: Business, account_id: int, data: AccountIn) -> Account:
    require(business, "accounting", WRITE)
    account = owned(db, Account, account_id, business, "Account")
    ensure_opening_editable(business, account.opening_balance, data.opening_balance)
    if account.is_system:
        # The books rely on what a system account is; only its name, opening balance and details can change.
        data = data.model_copy(update={"type": account.type, "subtype": account.subtype})
    _validate(data)
    if repository.name_taken(db, business.id, data.type, data.name, exclude_id=account.id):
        raise Conflict(f"An {data.type} account named {data.name} already exists")
    before = snapshot(account)
    old_name = account.name
    for k, v in {**data.model_dump(), "name": data.name.strip()}.items():
        setattr(account, k, v)
    if account.type == "expense" and account.name != old_name:
        repository.rename_expense_category(db, business.id, old_name, account.name)
    record(db, business, "update", account, before)
    db.flush()
    return account


def delete_account(db: Session, business: Business, account_id: int) -> None:
    require(business, "accounting", FULL)
    account = owned(db, Account, account_id, business, "Account")
    if account.is_system:
        raise BadRequest("System accounts can't be deleted")
    if repository.is_used(db, account):
        raise Conflict("This account has transactions, so it can't be deleted")
    ensure_opening_editable(business, account.opening_balance, 0)
    record(db, business, "delete", account, snapshot(account))
    db.delete(account)
