"""The CA's view across their client businesses, and onboarding a new client.

Only for chartered accountants: someone who is a CA on at least one business. They see only the businesses
where they are the CA; owners, accountants and staff get a 403 even if they call the API directly.
"""

import secrets
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import AuditLog, BankLine, Business, GstrImport, Invoice, Membership, Party, User
from ..security import get_current_user, hash_password
from ..services.accounting import ensure_chart, money_balances
from ..services.audit import record
from ..services.gstr import valid_gstin
from ..services.ledger import party_balances
from ..services.permissions import ROLE_LABEL
from ..services.ratelimit import REGISTER
from ..services.states import state_for_code

router = APIRouter(prefix="/clients", tags=["clients"])


def _month_bounds(today: date) -> tuple[date, date, str]:
    last = today.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last, last.strftime("%m%Y")


def _figures(db: Session, business: Business, today: date) -> dict:
    """The numbers a CA checks first. Cheap aggregates only: this runs for every client on one page."""
    bid = business.id
    movement = party_balances(db, bid)
    receivable = payable = 0.0
    for party_id, opening in db.execute(select(Party.id, Party.opening_balance).where(Party.business_id == bid)):
        bal = opening + movement.get(party_id, 0)
        if bal > 0:
            receivable += bal
        else:
            payable -= bal
    overdue = 0.0
    for inv in db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.adjustments))
        .where(
            Invoice.business_id == bid,
            Invoice.type == "sale",
            Invoice.due_date < today,
            Invoice.amount_paid < Invoice.total,
        )
    ):
        overdue += inv.balance_due
    first, last, period = _month_bounds(today)
    return {
        "receivable": round(receivable, 2),
        "payable": round(payable, 2),
        "overdue": round(overdue, 2),
        "cash_bank": round(sum(money_balances(db, bid).values()), 2),
        "bank_to_review": db.scalar(
            select(func.count()).where(BankLine.business_id == bid, BankLine.status == "unmatched")
        ),
        "gstr1_docs": db.scalar(
            select(func.count()).where(
                Invoice.business_id == bid, Invoice.type.in_(("sale", "credit_note")), Invoice.date.between(first, last)
            )
        ),
        "gstr2b_uploaded": db.scalar(
            select(func.count()).where(GstrImport.business_id == bid, GstrImport.period == period)
        )
        > 0,
    }


def ca_memberships(user: User, db: Session) -> list[Membership]:
    """The businesses where this user is the CA. None at all means the Clients page isn't for them."""
    found = list(
        db.scalars(
            select(Membership)
            .options(selectinload(Membership.business))
            .where(Membership.user_id == user.id, Membership.role == "ca")
        )
    )
    if not found:
        raise HTTPException(403, "The Clients page is only for chartered accountants")
    return found


@router.get("")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    today = date.today()
    _, last, _ = _month_bounds(today)
    rows = []
    for m in ca_memberships(user, db):
        b = m.business
        row = {
            "id": b.id,
            "name": b.name,
            "gstin": b.gstin,
            "state": b.state,
            "role": m.role,
            "role_label": ROLE_LABEL.get(m.role, m.role),
            "lock_date": b.lock_date,
            "last_activity": db.scalar(select(func.max(AuditLog.created_at)).where(AuditLog.business_id == b.id)),
            "members": db.scalar(select(func.count()).where(Membership.business_id == b.id)),
            "figures": _figures(db, b, today),
        }
        if row["last_activity"]:
            row["last_activity"] = row["last_activity"].isoformat() + "Z"
        rows.append(row)
    rows.sort(key=lambda r: r["name"].lower())
    return {"clients": rows, "last_month": last.strftime("%b %Y")}


class ClientIn(BaseModel):
    business_name: str = Field(min_length=1, max_length=200)
    owner_name: str = Field(min_length=1, max_length=100)
    owner_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    state: str | None = None
    phone: str | None = None


@router.post("", status_code=201)
def add_client(data: ClientIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Set up a client who isn't on Bahi yet: their business and login, with you already on their team.

    The client owns the business; you get a temporary password to hand them. A client who already uses Bahi
    adds you from their Team page instead, so nobody gains access to an existing account this way.
    """
    ca_memberships(user, db)
    REGISTER.hit(f"user:{user.id}")
    email = data.owner_email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, f"{email} already uses Bahi. Ask them to add you from Team in their account.")
    gstin = (data.gstin or "").strip().upper() or None
    if gstin and not valid_gstin(gstin):
        raise HTTPException(400, "That GSTIN isn't valid (check digit mismatch)")
    temporary = secrets.token_urlsafe(9)
    owner = User(name=data.owner_name.strip(), email=email, password_hash=hash_password(temporary))
    owner.business = Business(
        name=data.business_name.strip(),
        email=email,
        gstin=gstin,
        phone=data.phone,
        state=data.state or (state_for_code(gstin[:2]) if gstin else None),
    )
    db.add(owner)
    db.flush()
    business = owner.business
    db.add(Membership(user_id=owner.id, business_id=business.id, role="owner"))
    mine = Membership(user_id=user.id, business_id=business.id, role="ca")
    db.add(mine)
    ensure_chart(db, business)
    business.actor = user
    record(db, business, "create", mine)
    db.commit()
    return {"business_id": business.id, "owner_email": email, "temporary_password": temporary}
