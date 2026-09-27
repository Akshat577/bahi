"""Roles and what they may do. Checked on the server for every request; the UI only hides what would fail."""

from datetime import date

from fastapi import Depends, HTTPException, Request

from ..models import Business
from ..security import get_business

READ, WRITE, FULL = 1, 2, 3  # FULL = write + delete
LEVEL_NAME = {READ: "read", WRITE: "write", FULL: "full"}

AREAS = [
    "masters",
    "sales",
    "purchases",
    "payments",
    "expenses",
    "accounting",
    "banking",
    "gst",
    "reports",
    "audit",
    "settings",
    "team",
]

ROLES: dict[str, dict[str, int]] = {
    "owner": {a: FULL for a in AREAS},
    "accountant": {
        "masters": FULL,
        "sales": FULL,
        "purchases": FULL,
        "payments": FULL,
        "expenses": FULL,
        "accounting": FULL,
        "banking": FULL,
        "gst": FULL,
        "reports": READ,
        "audit": READ,
        "settings": READ,
    },
    # Billing staff: day-to-day entry, no deleting, no financial statements.
    "staff": {
        "masters": WRITE,
        "sales": WRITE,
        "purchases": WRITE,
        "payments": WRITE,
        "expenses": WRITE,
        "settings": READ,
    },
    # The CA reviews everything and owns the accounting side: journals, bank reconciliation, GST.
    "ca": {
        "masters": READ,
        "sales": READ,
        "purchases": READ,
        "payments": READ,
        "expenses": READ,
        "accounting": FULL,
        "banking": FULL,
        "gst": FULL,
        "reports": READ,
        "audit": READ,
        "settings": READ,
    },
}
CAN_LOCK = {"owner", "ca"}
ROLE_LABEL = {"owner": "Owner", "accountant": "Accountant", "staff": "Billing staff", "ca": "Chartered Accountant"}
_VERB = {READ: "view", WRITE: "change", FULL: "delete"}


def level(business: Business, area: str) -> int:
    return ROLES.get(getattr(business, "role", "owner"), {}).get(area, 0)


def require(business: Business, area: str, need: int) -> None:
    if level(business, area) < need:
        role = ROLE_LABEL.get(getattr(business, "role", ""), "your role")
        raise HTTPException(403, f"{role} can't {_VERB[need]} {area.replace('_', ' ')}")


def guard(area: str):
    """Router dependency: GET needs read, DELETE needs full, anything else needs write."""

    def check(request: Request, business: Business = Depends(get_business)) -> None:
        need = {"GET": READ, "HEAD": READ, "DELETE": FULL}.get(request.method, WRITE)
        require(business, area, need)

    return Depends(check)


def permissions(role: str) -> dict[str, str]:
    return {a: LEVEL_NAME[l] for a, l in ROLES.get(role, {}).items()}


# --- period lock ---


def ensure_open(business: Business, *dates: date | None) -> None:
    """Refuse changes to anything dated inside the locked period."""
    lock = business.lock_date
    if lock is None:
        return
    for d in dates:
        if d is not None and d <= lock:
            raise HTTPException(
                423, f"Books are locked up to {lock:%d %b %Y}. Ask the owner or your CA to unlock them."
            )


def ensure_opening_editable(business: Business, old: float, new: float) -> None:
    """Opening balances sit before every entry, so changing one rewrites locked periods too."""
    if business.lock_date is not None and round(old - new, 2) != 0:
        raise HTTPException(
            423, f"Books are locked up to {business.lock_date:%d %b %Y}, so opening balances can't change."
        )
