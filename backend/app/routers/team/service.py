"""Who can use a business, and in which role."""

import secrets

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.core.security import hash_password
from app.db.models import Business, Membership, User
from app.routers.team import repository
from app.routers.team.schemas import MemberIn, MemberOut
from app.shared.audit import record, snapshot
from app.shared.permissions import ROLE_LABEL

INVITABLE = ("accountant", "staff", "ca")


def to_out(m: Membership, business: Business) -> MemberOut:
    return MemberOut(
        id=m.id,
        user_id=m.user_id,
        name=m.user.name,
        email=m.user.email,
        role=m.role,
        role_label=ROLE_LABEL.get(m.role, m.role),
        is_you=m.user_id == business.actor.id,
    )


def _check_role(role: str) -> None:
    if role not in INVITABLE:
        raise BadRequest(f"Role must be one of: {', '.join(INVITABLE)}")


def _load(db: Session, business: Business, member_id: int) -> Membership:
    m = db.get(Membership, member_id)
    if m is None or m.business_id != business.id:
        raise NotFound("Member not found")
    return m


def list_members(db: Session, business: Business) -> list[MemberOut]:
    return [to_out(m, business) for m in repository.members(db, business.id)]


def add_member(db: Session, business: Business, data: MemberIn) -> tuple[Membership, str | None]:
    """Give someone access. An existing Bahi user (say, a CA with other clients) is simply added.

    Returns the membership and, for a new login created without a chosen password, the temporary one.
    """
    _check_role(data.role)
    email = data.email.strip().lower()
    user = repository.user_by_email(db, email)
    temporary = None
    if user is None:
        temporary = None if data.password else secrets.token_urlsafe(9)
        user = User(name=data.name.strip(), email=email, password_hash=hash_password(data.password or temporary))
        db.add(user)
        db.flush()
    elif repository.membership(db, user.id, business.id):
        raise Conflict(f"{email} is already on this team")
    member = Membership(user=user, business_id=business.id, role=data.role)
    db.add(member)
    record(db, business, "create", member)
    db.flush()
    return member, temporary


def change_role(db: Session, business: Business, member_id: int, role: str) -> Membership:
    _check_role(role)
    m = _load(db, business, member_id)
    if m.role == "owner":
        raise BadRequest("The owner's role can't be changed")
    before = snapshot(m)
    m.role = role
    record(db, business, "update", m, before)
    return m


def remove_member(db: Session, business: Business, member_id: int) -> None:
    m = _load(db, business, member_id)
    if m.role == "owner":
        raise BadRequest("The owner can't be removed")
    record(db, business, "delete", m, snapshot(m))
    db.delete(m)
