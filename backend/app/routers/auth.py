from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business, Membership, User
from ..schemas import LoginIn, MeOut, RegisterIn, TokenOut
from ..security import create_token, get_business, get_current_user, hash_password, verify_password
from ..services.accounting import ensure_chart
from ..services.permissions import CAN_LOCK, ROLE_LABEL, permissions
from ..services.ratelimit import FAILED_LOGIN, REGISTER

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, request: Request, db: Session = Depends(get_db)):
    REGISTER.hit(_ip(request))
    email = data.email.strip().lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(name=data.name.strip(), email=email, password_hash=hash_password(data.password))
    user.business = Business(name=data.business_name.strip(), email=email)
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, business_id=user.business.id, role="owner"))
    ensure_chart(db, user.business)
    db.commit()
    return TokenOut(access_token=create_token(user), user=user)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    keys = (f"email:{email}", f"ip:{_ip(request)}")
    for key in keys:  # checked before the (deliberately slow) password hash, so floods stay cheap
        FAILED_LOGIN.check(key)
    user = db.query(User).filter_by(email=email).first()
    if not user or not verify_password(data.password, user.password_hash):
        for key in keys:
            FAILED_LOGIN.hit(key)
        raise HTTPException(401, "Incorrect email or password")
    return TokenOut(access_token=create_token(user), user=user)


@router.get("/me", response_model=MeOut)
def me(
    user: User = Depends(get_current_user), business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    rows = db.execute(
        select(Membership.business_id, Business.name, Membership.role)
        .join(Business, Business.id == Membership.business_id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.role != "owner", Business.name)
    )
    return MeOut(
        user=user,
        business=business,
        role=business.role,
        role_label=ROLE_LABEL.get(business.role, business.role),
        permissions=permissions(business.role),
        can_lock=business.role in CAN_LOCK,
        businesses=[{"id": bid, "name": name, "role": role} for bid, name, role in rows],
    )


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6, max_length=128)


@router.post("/password", response_model=TokenOut)
def change_password(data: PasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Change the password and sign out every other session. Returns a fresh token for this one."""
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return TokenOut(access_token=create_token(user), user=user)
