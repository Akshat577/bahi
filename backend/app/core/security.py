import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Business, Membership, User
from app.db.session import get_db

_ITERATIONS = 390_000
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, expected = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(digest.hex(), expected)


def create_token(user: User) -> str:
    exp = datetime.now(UTC) + timedelta(hours=settings.TOKEN_TTL_HOURS)
    # "ver" ties the token to the user's current token_version; a password change bumps it.
    return jwt.encode(
        {"sub": str(user.id), "ver": user.token_version or 0, "exp": exp}, settings.SECRET_KEY, algorithm="HS256"
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, settings.SECRET_KEY, algorithms=["HS256"])
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    if user is None or payload.get("ver", 0) != (user.token_version or 0):
        raise unauthorized  # unknown user, or a token from before the last password change
    return user


def get_business(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Business:
    """The business this request acts on: the X-Business-Id header, else the user's own (or first) business."""
    stmt = select(Membership).where(Membership.user_id == user.id)
    wanted = request.headers.get("X-Business-Id", "")
    if wanted.isdigit():
        membership = db.scalar(stmt.where(Membership.business_id == int(wanted)))
        if membership is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have access to this business")
    else:
        membership = db.scalar(stmt.order_by(Membership.role != "owner", Membership.id))
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Business not found")
    business = db.get(Business, membership.business_id)
    # Not columns: who is acting (for the audit log) and in what role (for permissions).
    business.actor = user
    business.role = membership.role
    return business
