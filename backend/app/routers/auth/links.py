"""One-time links sent by email: password reset and address verification.

The tokens are signed with a key derived from settings.SECRET_KEY but different from the login-token key, so a
link token can never be used as a login. Nothing is stored: a reset link carries a fingerprint of the
current password hash, so it stops working as soon as the password changes (single use), and a
verification link stops working if the email changes.
"""

import hashlib
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest
from app.db.models import User

TTL = {"reset": timedelta(minutes=30), "verify": timedelta(days=3)}
_KEY = hashlib.sha256(f"{settings.SECRET_KEY}:email-links".encode()).hexdigest()


def _fingerprint(user: User, purpose: str) -> str:
    basis = user.password_hash if purpose == "reset" else user.email
    return hashlib.sha256(f"{purpose}:{user.id}:{basis}".encode()).hexdigest()[:24]


def make(user: User, purpose: str) -> str:
    exp = datetime.now(UTC) + TTL[purpose]
    claims = {"sub": str(user.id), "purpose": purpose, "fp": _fingerprint(user, purpose), "exp": exp}
    return jwt.encode(claims, _KEY, algorithm="HS256")


def read(db: Session, token: str, purpose: str) -> User:
    bad = BadRequest("This link is invalid or has expired. Ask for a new one.")
    try:
        claims = jwt.decode(token, _KEY, algorithms=["HS256"])
        user = db.get(User, int(claims["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise bad
    if user is None or claims.get("purpose") != purpose or claims.get("fp") != _fingerprint(user, purpose):
        raise bad
    return user
