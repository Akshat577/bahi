"""Accounts and sign-in: sign-up, password login, Google, password change and reset, email confirmation.

Rate limits are keyed by the caller's IP address, which the router passes in.
"""

import secrets

from sqlalchemy.orm import Session

from app.core.config import PASSWORD_MIN_LENGTH, settings
from app.core.errors import BadRequest, Conflict, Unauthorized
from app.core.ratelimit import FAILED_LOGIN, FORGOT_PASSWORD, REGISTER, VERIFY_RESEND
from app.core.security import hash_password, verify_password
from app.db.models import Business, Membership, User
from app.routers.auth import google as google_auth
from app.routers.auth import links, repository, tasks
from app.routers.auth.schemas import MeOut, RegisterIn
from app.routers.team.repository import user_by_email
from app.shared import mail
from app.shared.accounting import ensure_chart
from app.shared.permissions import CAN_LOCK, ROLE_LABEL, permissions
from app.worker import enqueue

DEMO_EMAIL = "demo@bahi.app"


def options(db: Session) -> dict:
    """What the login page can offer on this server. The demo login only exists where seed.py created it
    (not in production unless SEED_DEMO=true), so the page only mentions it then."""
    return {
        "google_client_id": settings.GOOGLE_CLIENT_ID or None,
        "email": mail.configured(),
        "password_min": PASSWORD_MIN_LENGTH,
        "demo": repository.exists(db, DEMO_EMAIL),
    }


def _new_owner(db: Session, name: str, email: str, password: str, business_name: str) -> User:
    user = User(name=name.strip(), email=email, password_hash=hash_password(password))
    user.business = Business(name=business_name.strip(), email=email)
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, business_id=user.business.id, role="owner"))
    ensure_chart(db, user.business)
    return user


def register(db: Session, data: RegisterIn, ip: str) -> User:
    REGISTER.hit(ip)
    email = data.email.strip().lower()
    if user_by_email(db, email):
        raise Conflict("An account with this email already exists")
    return _new_owner(db, data.name, email, data.password, data.business_name)


def login(db: Session, email: str, password: str, ip: str) -> User:
    email = email.strip().lower()
    keys = (f"email:{email}", f"ip:{ip}")
    for key in keys:  # checked before the (deliberately slow) password hash, so floods stay cheap
        FAILED_LOGIN.check(key)
    user = user_by_email(db, email)
    if not user or not verify_password(password, user.password_hash):
        for key in keys:
            FAILED_LOGIN.hit(key)
        raise Unauthorized("Incorrect email or password")
    return user


def me(db: Session, user: User, business: Business) -> MeOut:
    return MeOut(
        user=user,
        business=business,
        role=business.role,
        role_label=ROLE_LABEL.get(business.role, business.role),
        permissions=permissions(business.role),
        can_lock=business.role in CAN_LOCK,
        businesses=[
            {"id": bid, "name": name, "role": role} for bid, name, role in repository.businesses_of(db, user.id)
        ],
    )


def _sign_out_everywhere(user: User) -> None:
    user.token_version = (user.token_version or 0) + 1


def change_password(user: User, current: str, new: str) -> User:
    """Change the password and sign out every other session."""
    if not verify_password(current, user.password_hash):
        raise BadRequest("Current password is incorrect")
    user.password_hash = hash_password(new)
    _sign_out_everywhere(user)
    return user


def forgot_password(db: Session, email: str, ip: str) -> None:
    """Email a reset link. The caller answers the same whether or not the account exists, and the email is
    sent in the background, so neither the reply nor its timing tells anyone who uses Bahi."""
    email = email.strip().lower()
    FORGOT_PASSWORD.hit(f"ip:{ip}")
    FORGOT_PASSWORD.hit(f"email:{email}")
    user = user_by_email(db, email)
    if user:
        enqueue(tasks.send_reset_email, user.email, user.name, links.make(user, "reset"))


def reset_password(db: Session, token: str, new: str) -> User:
    """Set a new password from an emailed link and sign out every session."""
    user = links.read(db, token, "reset")
    user.password_hash = hash_password(new)
    _sign_out_everywhere(user)
    user.email_verified = True  # they just read mail sent to it
    FAILED_LOGIN.reset_key(f"email:{user.email}")
    return user


def send_verification(user: User) -> None:
    """Queue the confirmation email. Call after the user is committed."""
    enqueue(tasks.send_verify_email, user.email, user.name, links.make(user, "verify"))


def verify_email(db: Session, token: str) -> User:
    user = links.read(db, token, "verify")
    user.email_verified = True
    return user


def resend_verification(user: User) -> bool:
    if user.email_verified:
        return False
    VERIFY_RESEND.hit(f"user:{user.id}")
    send_verification(user)
    return True


def google(db: Session, credential: str, business_name: str | None, ip: str) -> User | dict:
    """Sign in with a Google ID token. An existing Bahi account with the same (Google-verified) email is linked,
    so team members and CAs keep their access. A new person gets `{"signup": ...}` back, to be asked for a
    business name and call again with it."""
    claims = google_auth.verify(credential)
    email = claims["email"].strip().lower()
    user = repository.user_by_google_sub(db, claims["sub"])
    if user is None:
        user = user_by_email(db, email)
        if user is not None:
            if user.google_sub and user.google_sub != claims["sub"]:
                raise Conflict("This Bahi account is linked to a different Google account")
            user.google_sub = claims["sub"]
            user.email_verified = True
    if user is None:
        name = (claims.get("name") or email.split("@")[0])[:100]
        if not (business_name or "").strip():
            return {"signup": {"email": email, "name": name}}
        REGISTER.hit(ip)
        # No password: they sign in with Google, or set one later through "Forgot password".
        user = _new_owner(db, name, email, secrets.token_urlsafe(32), business_name)
        user.google_sub = claims["sub"]
        user.email_verified = True
    return user
