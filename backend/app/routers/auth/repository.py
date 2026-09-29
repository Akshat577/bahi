"""Queries for sign-in. (Users by email live in the team repository, which the clients page also uses.)"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Business, Membership, User


def user_by_google_sub(db: Session, sub: str) -> User | None:
    return db.scalar(select(User).where(User.google_sub == sub))


def exists(db: Session, email: str) -> bool:
    return db.scalar(select(User.id).where(User.email == email)) is not None


def businesses_of(db: Session, user_id: int) -> list[tuple[int, str, str]]:
    """(business id, name, role) for every business the user belongs to; their own first."""
    return list(
        db.execute(
            select(Membership.business_id, Business.name, Membership.role)
            .join(Business, Business.id == Membership.business_id)
            .where(Membership.user_id == user_id)
            .order_by(Membership.role != "owner", Business.name)
        )
    )
