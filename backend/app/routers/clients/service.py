"""The CA's view across their client businesses, and onboarding a new client.

Only for chartered accountants: someone who is a CA on at least one business. They see only the businesses
where they are the CA; owners, accountants and staff are refused even if they call the API directly.
"""

import secrets
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, Forbidden
from app.core.ratelimit import REGISTER
from app.core.security import hash_password
from app.db.models import Business, Membership, User
from app.routers.clients import repository
from app.routers.clients.schemas import ClientIn
from app.routers.gst.service import valid_gstin
from app.routers.team.repository import user_by_email
from app.shared.accounting import ensure_chart, money_balances
from app.shared.audit import record
from app.shared.ledger import party_balances
from app.shared.permissions import ROLE_LABEL
from app.shared.states import state_for_code


def last_month(today: date) -> tuple[date, date, str]:
    """First day, last day and GST period code (MMYYYY) of the month before `today`."""
    last = today.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last, last.strftime("%m%Y")


def ca_memberships(db: Session, user: User) -> list[Membership]:
    found = repository.ca_memberships(db, user.id)
    if not found:
        raise Forbidden("The Clients page is only for chartered accountants")
    return found


def figures(db: Session, business: Business, today: date) -> dict:
    """The numbers a CA checks first."""
    bid = business.id
    movement = party_balances(db, bid)
    receivable = payable = 0.0
    for party_id, opening in repository.party_openings(db, bid):
        bal = opening + movement.get(party_id, 0)
        if bal > 0:
            receivable += bal
        else:
            payable -= bal
    overdue = sum(inv.balance_due for inv in repository.overdue_sales(db, bid, today))
    first, last, period = last_month(today)
    return {
        "receivable": round(receivable, 2),
        "payable": round(payable, 2),
        "overdue": round(overdue, 2),
        "cash_bank": round(sum(money_balances(db, bid).values()), 2),
        "bank_to_review": repository.unmatched_bank_lines(db, bid),
        "gstr1_docs": repository.gstr1_documents(db, bid, first, last),
        "gstr2b_uploaded": repository.gstr2b_uploaded(db, bid, period),
    }


def overview(db: Session, user: User) -> dict:
    today = date.today()
    _, last, _ = last_month(today)
    rows = []
    for m in ca_memberships(db, user):
        b = m.business
        activity = repository.last_activity(db, b.id)
        rows.append(
            {
                "id": b.id,
                "name": b.name,
                "gstin": b.gstin,
                "state": b.state,
                "role": m.role,
                "role_label": ROLE_LABEL.get(m.role, m.role),
                "lock_date": b.lock_date,
                "last_activity": activity.isoformat() + "Z" if activity else None,
                "members": repository.member_count(db, b.id),
                "figures": figures(db, b, today),
            }
        )
    rows.sort(key=lambda r: r["name"].lower())
    return {"clients": rows, "last_month": last.strftime("%b %Y")}


def add_client(db: Session, user: User, data: ClientIn) -> tuple[Business, str]:
    """Set up a client who isn't on Bahi yet: their business and login, with the CA already on their team.

    The client owns the business; the CA gets a temporary password to hand them. A client who already uses
    Bahi adds their CA from Team instead, so nobody gains access to an existing account this way.
    """
    ca_memberships(db, user)
    REGISTER.hit(f"user:{user.id}")
    email = data.owner_email.strip().lower()
    if user_by_email(db, email):
        raise Conflict(f"{email} already uses Bahi. Ask them to add you from Team in their account.")
    gstin = (data.gstin or "").strip().upper() or None
    if gstin and not valid_gstin(gstin):
        raise BadRequest("That GSTIN isn't valid (check digit mismatch)")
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
    db.flush()
    return business, temporary
