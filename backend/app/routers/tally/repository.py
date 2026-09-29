"""Queries for Tally sync keys."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Membership, TallySyncKey, User


def active_keys(db: Session, business_id: int) -> list[TallySyncKey]:
    return list(
        db.scalars(
            select(TallySyncKey)
            .where(TallySyncKey.business_id == business_id, TallySyncKey.revoked_at.is_(None))
            .order_by(TallySyncKey.id.desc())
        )
    )


def active_key_by_hash(db: Session, key_hash: str) -> TallySyncKey | None:
    return db.scalar(select(TallySyncKey).where(TallySyncKey.key_hash == key_hash, TallySyncKey.revoked_at.is_(None)))


def owner_of(db: Session, business_id: int) -> User:
    return db.scalar(select(Membership).where(Membership.business_id == business_id, Membership.role == "owner")).user
