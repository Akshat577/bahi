"""Look up a GSTIN's registered details, for autofilling parties.

Live data comes from gstinapi.in, which reads the GST network through a GSP. The GST portal's own search
needs a captcha and has no free API. Lookups cost credits, so:
  - the GSTIN is validated (format and check digit) before any call;
  - results are cached for 30 days, across businesses;
  - with no API key, only what the GSTIN itself encodes (state, PAN, kind of entity) is returned, plus the
    trade name from any GSTR-2B the business has uploaded.
"""

import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, NotFound, Unavailable, UpstreamError
from app.core.ratelimit import GSTIN_LOOKUP
from app.db.models import Business, GstinCache, GstrImport, Party
from app.routers.gst.service import valid_gstin
from app.shared.permissions import WRITE, require
from app.shared.states import state_for_code

log = logging.getLogger(__name__)
CACHE_DAYS = 30
NOT_FOUND_HOURS = 24  # a "not registered" answer is remembered briefly, so retyping it doesn't call again
NOT_FOUND = "This GSTIN isn't registered in the GST database. Check the number."

# 4th character of the PAN inside a GSTIN.
ENTITY = {
    "P": "Individual / Proprietor",
    "C": "Company",
    "H": "Hindu Undivided Family",
    "F": "Firm / LLP",
    "A": "Association of Persons",
    "T": "Trust",
    "B": "Body of Individuals",
    "L": "Local Authority",
    "J": "Artificial Juridical Person",
    "G": "Government",
}


def live() -> bool:
    return bool(settings.GSTIN_API_KEY)


def offline(gstin: str) -> dict:
    return {"gstin": gstin, "state": state_for_code(gstin[:2]), "pan": gstin[2:12], "entity_type": ENTITY.get(gstin[5])}


def fetch(gstin: str) -> dict:
    """Call the provider. Raises a domain error with a message fit for the user."""
    try:
        r = httpx.get(settings.GSTIN_API_URL + gstin, headers={"x-api-key": settings.GSTIN_API_KEY}, timeout=12)
    except httpx.HTTPError as e:
        log.warning("GSTIN lookup failed: %s", e)
        raise UpstreamError("Couldn't reach the GST lookup service. Fill the details by hand or try again.") from e
    if r.status_code == 200:
        return (r.json() or {}).get("data") or {}
    reason = ""
    try:
        reason = r.json().get("error") or ""
    except ValueError:
        pass
    log.warning("GSTIN lookup %s -> %s %s", gstin, r.status_code, reason)
    if r.status_code == 404:
        raise NotFound(NOT_FOUND)
    if r.status_code in (401, 402, 403):
        raise Unavailable("GSTIN lookup isn't available right now (the lookup key is invalid or out of credits).")
    if r.status_code in (429, 502, 503):
        raise Unavailable("The GST lookup service is busy. Try again in a minute.")
    raise UpstreamError(f"GST lookup failed ({r.status_code}). Fill the details by hand.")


def _shape(gstin: str, d: dict) -> dict:
    addr = d.get("address_details") or {}
    return {
        **offline(gstin),
        "legal_name": d.get("legal_name"),
        "trade_name": d.get("trade_name"),
        "status": d.get("status"),
        "taxpayer_type": d.get("taxpayer_type"),
        "constitution": d.get("business_constitution"),
        "registration_date": d.get("registration_date"),
        "cancellation_date": d.get("cancellation_date"),
        "address": d.get("address"),
        "pincode": d.get("pincode") or addr.get("pincode"),
        "city": d.get("city") or addr.get("city") or addr.get("district"),
    }


def _store(db: Session, cached: GstinCache | None, gstin: str, data: dict, now: datetime) -> None:
    if cached:
        cached.data, cached.fetched_at = data, now
    else:
        db.add(GstinCache(gstin=gstin, data=data, fetched_at=now))
    try:
        db.commit()
    except IntegrityError:  # another request cached the same GSTIN a moment ago; theirs is as good
        db.rollback()


def lookup(db: Session, business: Business, gstin: str, refresh: bool = False) -> dict:
    gstin = gstin.strip().upper()
    if not valid_gstin(gstin):
        raise BadRequest("That isn't a valid GSTIN. Check for a typo: the last character is a check digit.")

    existing = db.scalar(select(Party).where(Party.business_id == business.id, Party.gstin == gstin))
    result: dict
    if live():
        cached = db.get(GstinCache, gstin)
        now = datetime.now(UTC).replace(tzinfo=None)
        missing = bool(cached and cached.data.get("_not_found"))
        max_age = timedelta(hours=NOT_FOUND_HOURS) if missing else timedelta(days=CACHE_DAYS)
        fresh = cached and cached.fetched_at.replace(tzinfo=None) > now - max_age
        if cached and fresh and not refresh:
            if missing:
                raise NotFound(NOT_FOUND)
            data, fetched_at, from_cache = cached.data, cached.fetched_at, True
        else:
            try:
                data = fetch(gstin)
            except NotFound:
                _store(db, cached, gstin, {"_not_found": True}, now)
                raise
            fetched_at, from_cache = now, False
            _store(db, cached, gstin, data, now)
        result = {
            **_shape(gstin, data),
            "source": "gst",
            "cached": from_cache,
            "fetched_at": fetched_at.isoformat() + "Z",
        }
    else:
        result = {**offline(gstin), "source": "offline"}
        # A supplier in an uploaded GSTR-2B carries its trade name there.
        for imp in db.scalars(
            select(GstrImport).where(GstrImport.business_id == business.id).order_by(GstrImport.id.desc())
        ):
            name = next((d.get("trade_name") for d in imp.docs if d.get("ctin") == gstin and d.get("trade_name")), None)
            if name:
                result.update(trade_name=name, source="gstr2b")
                break
    result["existing_party"] = {"id": existing.id, "name": existing.name} if existing else None
    return result


def lookup_for_user(db: Session, business: Business, gstin: str, refresh: bool = False) -> dict:
    """A lookup asked for from the app. They spend paid credits, so only roles that create parties may run them,
    and each business has an hourly limit."""
    require(business, "masters", WRITE)
    GSTIN_LOOKUP.hit(f"business:{business.id}")
    return lookup(db, business, gstin, refresh)
