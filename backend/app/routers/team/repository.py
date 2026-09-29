"""Queries for users and their memberships of businesses. Also used by sign-in and the clients page."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Membership, User


def user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def membership(db: Session, user_id: int, business_id: int) -> Membership | None:
    return db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.business_id == business_id))


def members(db: Session, business_id: int) -> list[Membership]:
    """The owner first, then everyone else in the order they joined."""
    return list(
        db.scalars(
            select(Membership)
            .options(selectinload(Membership.user))
            .where(Membership.business_id == business_id)
            .order_by(Membership.role != "owner", Membership.id)
        )
    )
