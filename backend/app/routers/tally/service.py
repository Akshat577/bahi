"""Tally workflows: export files, what an export contains, ledger name mapping, and sync keys.

The XML itself is built in export.py. A sync key lets the connector on the Tally PC fetch this business's
export without a login; only the key's SHA-256 is stored, and it can read nothing else.
"""

import hashlib
import secrets
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.core.errors import NotFound, Unauthorized
from app.core.ratelimit import RateLimit
from app.db.models import Business, TallySyncKey
from app.routers.tally import export as tally
from app.routers.tally import repository
from app.routers.tally.schemas import MappingIn
from app.shared.permissions import READ, WRITE, require

SYNC_EXPORTS = RateLimit(120, 60 * 60, "Tally sync requests")  # per key


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def export_file(
    db: Session,
    business: Business,
    part: str,
    date_from: date | None,
    date_to: date | None,
    company: str | None,
    openings: bool,
    billwise: bool,
) -> tuple[str, str]:
    """The masters or vouchers XML for a period, and its file name."""
    require(business, "reports", READ)
    ex = tally.TallyExport(db, business)
    stamp = f"{date_from or 'start'}_to_{date_to or date.today()}"
    if part == "masters":
        return ex.masters_xml(date_from, openings, billwise, company), f"Bahi_masters_{stamp}.xml"
    xml, _ = ex.vouchers_xml(date_from, date_to, billwise, company)
    return xml, f"Bahi_transactions_{stamp}.xml"


def summary(db: Session, business: Business, date_from: date | None, date_to: date | None) -> dict:
    """What an export of this period contains, before downloading it."""
    require(business, "reports", READ)
    ex = tally.TallyExport(db, business)
    counts: dict[str, int] = {}
    for v in ex.books.vouchers(date_from, date_to):
        if v.kind != "Opening":
            t = ex.voucher_type(v)
            counts[t] = counts.get(t, 0) + 1
    return {"vouchers": counts, "total": sum(counts.values()), "ledgers": len(ex.ledgers)}


def ledgers(db: Session, business: Business, date_from: date | None) -> dict:
    require(business, "reports", READ)
    return {"groups": tally.TALLY_GROUPS, "ledgers": tally.ledger_list(db, business, date_from)}


def save_ledgers(db: Session, business: Business, items: list[MappingIn]) -> None:
    require(business, "accounting", WRITE)
    for m in items:
        tally.save_mapping(db, business, m.kind, m.ref_id, m.tally_name, m.tally_group)


def list_keys(db: Session, business: Business) -> list[dict]:
    require(business, "accounting", WRITE)
    return [
        {
            "id": k.id,
            "label": k.label,
            "prefix": k.prefix,
            "created_by": k.created_by,
            "created_at": k.created_at.isoformat() + "Z",
            "last_used_at": k.last_used_at.isoformat() + "Z" if k.last_used_at else None,
        }
        for k in repository.active_keys(db, business.id)
    ]


def create_key(db: Session, business: Business, label: str) -> str:
    """A new key, returned once. It can only read this business's Tally export, nothing else."""
    require(business, "accounting", WRITE)
    key = "bahi_tk_" + secrets.token_urlsafe(32)
    db.add(
        TallySyncKey(
            business_id=business.id,
            label=label.strip(),
            key_hash=_hash(key),
            prefix=key[:14],
            created_by=business.actor.name,
        )
    )
    return key


def revoke_key(db: Session, business: Business, key_id: int) -> None:
    require(business, "accounting", WRITE)
    k = db.get(TallySyncKey, key_id)
    if k is None or k.business_id != business.id:
        raise NotFound("Key not found")
    k.revoked_at = _now()


def business_for_key(db: Session, key: str | None) -> Business:
    """The business a sync key belongs to, acting as its owner (the key only reaches the read-only export).
    Records when the key was last used; the caller commits."""
    if not key:
        raise Unauthorized("Missing X-Tally-Key")
    k = repository.active_key_by_hash(db, _hash(key))
    if k is None:
        raise Unauthorized("This Tally sync key is invalid or was revoked")
    SYNC_EXPORTS.hit(f"key:{k.id}")
    k.last_used_at = _now()
    business = db.get(Business, k.business_id)
    business.role = "owner"
    business.actor = repository.owner_of(db, business.id)
    return business
