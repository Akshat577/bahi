import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import GOOGLE_CLIENT_ID, PASSWORD_MIN_LENGTH
from ..db import get_db
from ..models import Business, Membership, User
from ..schemas import LoginIn, MeOut, RegisterIn, TokenOut, UserOut
from ..security import create_token, get_business, get_current_user, hash_password, verify_password
from ..services import google_auth, links, mail
from ..services.accounting import ensure_chart
from ..services.permissions import CAN_LOCK, ROLE_LABEL, permissions
from ..services.ratelimit import FAILED_LOGIN, FORGOT_PASSWORD, REGISTER, VERIFY_RESEND

router = APIRouter(prefix="/auth", tags=["auth"])


DEMO_EMAIL = "demo@bahi.app"


@router.get("/options")
def options(db: Session = Depends(get_db)):
    """What the login page can offer on this server. The demo login only exists where seed.py created it
    (not in production unless SEED_DEMO=true), so the page only mentions it then."""
    return {
        "google_client_id": GOOGLE_CLIENT_ID or None,
        "email": mail.configured(),
        "password_min": PASSWORD_MIN_LENGTH,
        "demo": db.scalar(select(User.id).where(User.email == DEMO_EMAIL)) is not None,
    }


def _new_owner(db: Session, name: str, email: str, password: str, business_name: str) -> User:
    user = User(name=name.strip(), email=email, password_hash=hash_password(password))
    user.business = Business(name=business_name.strip(), email=email)
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, business_id=user.business.id, role="owner"))
    ensure_chart(db, user.business)
    return user


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    REGISTER.hit(_ip(request))
    email = data.email.strip().lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = _new_owner(db, data.name, email, data.password, data.business_name)
    db.commit()
    tasks.add_task(mail.send_verify, user.email, user.name, links.make(user, "verify"))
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
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


@router.post("/password", response_model=TokenOut)
def change_password(data: PasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Change the password and sign out every other session. Returns a fresh token for this one."""
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return TokenOut(access_token=create_token(user), user=user)


# --- forgot password ---


class ForgotIn(BaseModel):
    email: str = Field(max_length=255)


@router.post("/forgot")
def forgot_password(data: ForgotIn, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Email a reset link. The answer is the same whether or not the account exists, and the email goes out
    after the response, so neither the reply nor its timing tells anyone who uses Bahi."""
    email = data.email.strip().lower()
    FORGOT_PASSWORD.hit(f"ip:{_ip(request)}")
    FORGOT_PASSWORD.hit(f"email:{email}")
    user = db.query(User).filter_by(email=email).first()
    if user:
        tasks.add_task(mail.send_reset, user.email, user.name, links.make(user, "reset"))
    return {"ok": True}


class ResetIn(BaseModel):
    token: str = Field(max_length=2000)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


@router.post("/reset", response_model=TokenOut)
def reset_password(data: ResetIn, db: Session = Depends(get_db)):
    """Set a new password from an emailed link, sign out every session, and log in here."""
    user = links.read(db, data.token, "reset")
    user.password_hash = hash_password(data.new_password)
    user.token_version = (user.token_version or 0) + 1
    user.email_verified = True  # they just read mail sent to it
    db.commit()
    FAILED_LOGIN.reset_key(f"email:{user.email}")
    return TokenOut(access_token=create_token(user), user=user)


# --- email verification ---


class TokenIn(BaseModel):
    token: str = Field(max_length=2000)


@router.post("/verify-email")
def verify_email(data: TokenIn, db: Session = Depends(get_db)):
    user = links.read(db, data.token, "verify")
    user.email_verified = True
    db.commit()
    return {"ok": True, "email": user.email}


@router.post("/verify-email/resend")
def resend_verification(tasks: BackgroundTasks, user: User = Depends(get_current_user)):
    if user.email_verified:
        return {"ok": True, "sent": False}
    VERIFY_RESEND.hit(f"user:{user.id}")
    tasks.add_task(mail.send_verify, user.email, user.name, links.make(user, "verify"))
    return {"ok": True, "sent": True}


# --- sign in with Google ---


class GoogleIn(BaseModel):
    credential: str = Field(max_length=4000)
    business_name: str | None = Field(default=None, max_length=200)


@router.post("/google")
def google(data: GoogleIn, request: Request, db: Session = Depends(get_db)):
    """Log in with a Google ID token. An existing Bahi account with the same (Google-verified) email is linked,
    so team members and CAs keep their access. A new person gets `{"signup": ...}` back and is asked for a
    business name, then calls again with it."""
    claims = google_auth.verify(data.credential)
    email = claims["email"].strip().lower()
    user = db.scalar(select(User).where(User.google_sub == claims["sub"]))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            if user.google_sub and user.google_sub != claims["sub"]:
                raise HTTPException(409, "This Bahi account is linked to a different Google account")
            user.google_sub = claims["sub"]
            user.email_verified = True
    if user is None:
        name = (claims.get("name") or email.split("@")[0])[:100]
        if not (data.business_name or "").strip():
            return {"signup": {"email": email, "name": name}}
        REGISTER.hit(_ip(request))
        # No password: they sign in with Google, or set one later through "Forgot password".
        user = _new_owner(db, name, email, secrets.token_urlsafe(32), data.business_name)
        user.google_sub = claims["sub"]
        user.email_verified = True
    db.commit()
    return {"access_token": create_token(user), "token_type": "bearer", "user": UserOut.model_validate(user)}
