import secrets

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import PASSWORD_MIN_LENGTH
from ..db import get_db
from ..models import Business, Membership, User
from ..security import get_business, hash_password
from ..services.audit import record, snapshot
from ..services.permissions import ROLE_LABEL, guard

router = APIRouter(prefix="/team", dependencies=[guard("team")], tags=["team"])

INVITABLE = ("accountant", "staff", "ca")


class MemberOut(BaseModel):
    id: int
    user_id: int
    name: str
    email: str
    role: str
    role_label: str
    is_you: bool


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    role: str
    password: str | None = Field(default=None, min_length=PASSWORD_MIN_LENGTH, max_length=128)


class MemberAdded(BaseModel):
    member: MemberOut
    # Only when a new login was created without a chosen password: shown once, share it privately.
    temporary_password: str | None = None


class RoleIn(BaseModel):
    role: str


def _out(m: Membership, business: Business) -> MemberOut:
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
        raise HTTPException(400, f"Role must be one of: {', '.join(INVITABLE)}")


def _load(db: Session, business: Business, member_id: int) -> Membership:
    m = db.get(Membership, member_id)
    if m is None or m.business_id != business.id:
        raise HTTPException(404, "Member not found")
    return m


@router.get("", response_model=list[MemberOut])
def list_members(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Membership)
        .options(selectinload(Membership.user))
        .where(Membership.business_id == business.id)
        .order_by(Membership.role != "owner", Membership.id)
    )
    return [_out(m, business) for m in rows]


@router.post("", response_model=MemberAdded, status_code=201)
def add_member(data: MemberIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Give someone access. An existing Bahi user (say, a CA with other clients) is simply added."""
    _check_role(data.role)
    email = data.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    temporary = None
    if user is None:
        temporary = None if data.password else secrets.token_urlsafe(9)
        user = User(name=data.name.strip(), email=email, password_hash=hash_password(data.password or temporary))
        db.add(user)
        db.flush()
    elif db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.business_id == business.id)):
        raise HTTPException(409, f"{email} is already on this team")
    member = Membership(user=user, business_id=business.id, role=data.role)
    db.add(member)
    record(db, business, "create", member)
    db.commit()
    return MemberAdded(member=_out(member, business), temporary_password=temporary)


@router.put("/{member_id}", response_model=MemberOut)
def change_role(
    member_id: int, data: RoleIn, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    _check_role(data.role)
    m = _load(db, business, member_id)
    if m.role == "owner":
        raise HTTPException(400, "The owner's role can't be changed")
    before = snapshot(m)
    m.role = data.role
    record(db, business, "update", m, before)
    db.commit()
    return _out(m, business)


@router.delete("/{member_id}", status_code=204)
def remove(member_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    m = _load(db, business, member_id)
    if m.role == "owner":
        raise HTTPException(400, "The owner can't be removed")
    record(db, business, "delete", m, snapshot(m))
    db.delete(m)
    db.commit()
    return Response(status_code=204)
