"""Reading a supplier's bill (photo or PDF) into a draft purchase.

The AI reads the bill; this module decides what to trust. It matches the supplier and items to the books,
snaps GST rates to real slabs, spots rates printed inclusive of GST, and checks the lines add up to the
bill's total. Nothing is saved: the draft opens in the purchase form for a person to check, because a
misread digit would otherwise go straight into the books and the GST returns.
"""

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Unavailable, UpstreamError
from app.core.ratelimit import BILL_SCAN
from app.db.models import Business, Invoice, Item, Party
from app.routers.gst.service import valid_gstin
from app.shared import ai
from app.shared.gst import compute_invoice, r2
from app.shared.permissions import WRITE, require
from app.shared.states import state_by_name, state_for_code

MAX_BILL = 10 * 1024 * 1024
GST_SLABS = (0, 0.25, 3, 5, 12, 18, 28, 40)  # same list as the purchase form
SIGNATURES = (
    (b"%PDF", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG", "image/png"),
)
_MS = re.compile(r"\bm\s*[/.]?\s*s\b\.?")  # "M/s", "M/S.", "Ms" before a firm's name
_LEGAL = re.compile(r"\b(pvt|private|ltd|limited|llp|and|co|company|the)\b")


def sniff(raw: bytes) -> str:
    """The file's real type from its first bytes (the browser's label can't be trusted)."""
    for magic, mime in SIGNATURES:
        if raw.startswith(magic):
            return mime
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheif"):
        return "image/heic"
    raise BadRequest("Upload a photo (JPEG, PNG, WebP, HEIC) or a PDF of the bill")


def _name_key(name: str) -> str:
    """'M/s Sharma Steel Pvt. Ltd.' and 'SHARMA STEEL PRIVATE LIMITED' both become 'sharma steel'."""
    text = re.sub(r"[^a-z0-9 ]", " ", _MS.sub(" ", name.lower()).replace("&", " and "))
    return " ".join(_LEGAL.sub(" ", text).split())


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip()[:10])
    except ValueError:
        return None


def _snap(rate: float | None) -> tuple[float, bool]:
    """The nearest real GST slab, and whether the printed rate needed moving to get there."""
    if rate is None:
        return 0, False
    best = min(GST_SLABS, key=lambda s: abs(s - rate))
    return (best, abs(best - rate) > 0.01) if abs(best - rate) <= 1 else (round(rate, 2), False)


def _total(lines: list[dict], interstate: bool) -> float:
    return compute_invoice([dict(line) for line in lines], interstate)["total"] if lines else 0.0


def read_bill(db: Session, business: Business, raw: bytes) -> dict:
    require(business, "purchases", WRITE)
    mime = sniff(raw)
    if not ai.available():
        raise Unavailable("Reading bills needs AI. Ask the owner to add a Gemini key to the server.")
    BILL_SCAN.hit(f"business:{business.id}")
    try:
        bill = ai.extract_bill(raw, mime, business.name, business.gstin)
    except ai.AIError as e:
        raise UpstreamError(str(e)) from e
    return draft_from(db, business, bill)


def draft_from(db: Session, business: Business, bill: dict) -> dict:
    """Turn what the AI read into a draft purchase, with plain-language warnings for anything doubtful."""
    warnings: list[str] = []
    sup = bill.get("supplier") or {}

    # --- supplier ---
    gstin = re.sub(r"\s", "", (sup.get("gstin") or "")).upper() or None
    if gstin and business.gstin and gstin == business.gstin.upper():
        warnings.append("The GSTIN read as the supplier's is your own. Check the supplier details.")
        gstin = None
    if gstin and not valid_gstin(gstin):
        warnings.append(f"The supplier GSTIN on the bill ({gstin}) doesn't check out. It may be misread.")
        gstin = None
    state = state_for_code(gstin[:2]) if gstin else state_by_name(sup.get("state"))
    supplier = {
        "name": (sup.get("name") or "").strip()[:200] or None,
        "gstin": gstin,
        "state": state,
        "address": (sup.get("address") or "").strip() or None,
        "phone": (sup.get("phone") or "").strip()[:30] or None,
        "email": (sup.get("email") or "").strip()[:200] or None,
    }
    party = None
    if gstin:
        party = db.scalar(select(Party).where(Party.business_id == business.id, Party.gstin == gstin))
    if party is None and supplier["name"]:
        key = _name_key(supplier["name"])
        party = next(
            (p for p in db.scalars(select(Party).where(Party.business_id == business.id)) if _name_key(p.name) == key),
            None,
        )
    if party is None and not supplier["name"]:
        warnings.append("Couldn't read the supplier's name. Pick or add the supplier.")
    state = state or (party.state if party else None)

    # --- tax type: IGST on the bill means inter-state ---
    if bill.get("igst"):
        interstate = True
    elif bill.get("cgst") or bill.get("sgst"):
        interstate = False
    else:
        interstate = bool(state and business.state and state != business.state)
    if interstate and not state:
        warnings.append("The bill charges IGST but the supplier's state couldn't be read. Set the place of supply.")
    place = (state if interstate else business.state) or business.state

    # --- lines ---
    items = {i.name.strip().lower(): i for i in db.scalars(select(Item).where(Item.business_id == business.id))}
    lines, moved = [], []
    for raw_line in bill.get("lines") or []:
        name = (raw_line.get("description") or "").strip()
        if not name:
            continue
        qty = raw_line.get("quantity") or 1
        rate = raw_line.get("rate")
        if rate is None and raw_line.get("amount") is not None and qty:
            rate = raw_line["amount"] / qty
        tax, snapped = _snap(raw_line.get("gst_rate"))
        if snapped:
            moved.append(f"{name}: {raw_line['gst_rate']}% → {tax}%")
        item = items.get(name.lower())
        lines.append(
            {
                "item_id": item.id if item else None,
                "name": name[:200],
                "hsn": (raw_line.get("hsn") or (item.hsn if item else None) or "").strip()[:20] or None,
                "qty": max(float(qty), 0.001),
                "unit": (raw_line.get("unit") or (item.unit if item else None) or "").strip().upper()[:20] or None,
                "rate": round(max(float(rate or 0), 0), 2),
                "discount_pct": min(max(float(raw_line.get("discount_percent") or 0), 0), 100),
                "tax_rate": tax,
            }
        )
    if not lines:
        raise BadRequest("Couldn't find any items on this bill. Try a clearer, straight photo of the whole bill.")
    if moved:
        warnings.append("GST rates adjusted to the nearest slab: " + "; ".join(moved[:5]))

    # --- does it add up? ---
    printed = bill.get("grand_total")
    total = _total(lines, interstate)
    if bill.get("rates_include_gst") or (printed and abs(total - printed) > 1):
        exclusive = [{**ln, "rate": round(ln["rate"] / (1 + ln["tax_rate"] / 100), 2)} for ln in lines]
        excl_total = _total(exclusive, interstate)
        if printed is None or abs(excl_total - printed) <= max(1, abs(printed) * 0.002):
            if any(ln["tax_rate"] for ln in lines):
                warnings.append("The rates on the bill include GST, so they were converted to before-GST rates.")
            lines, total = exclusive, excl_total
    if printed and abs(total - printed) > 1:
        warnings.append(
            f"The lines add up to ₹{total:,.2f} but the bill's total is ₹{printed:,.2f}. "
            "Check quantities, rates and GST %."
        )

    # --- dates and number ---
    bill_date = _parse_date(bill.get("invoice_date"))
    if bill_date is None:
        warnings.append("Couldn't read the bill date; today's date is filled in.")
    elif bill_date > date.today() + timedelta(days=2):
        warnings.append(f"The bill date reads as {bill_date:%d %b %Y}, in the future. Check it.")
    number = (bill.get("invoice_number") or "").strip()[:50] or None
    if not number:
        warnings.append("Couldn't read the bill number.")
    duplicate = None
    if number and party:
        dup = db.scalar(
            select(Invoice).where(
                Invoice.business_id == business.id,
                Invoice.type == "purchase",
                Invoice.party_id == party.id,
                Invoice.number == number,
            )
        )
        if dup:
            duplicate = {"id": dup.id, "number": dup.number}
            warnings.append(f"Bill {number} from {party.name} is already in your books.")

    return {
        "supplier": supplier,
        "party_id": party.id if party else None,
        "number": number,
        "date": (bill_date or date.today()).isoformat(),
        "due_date": (d.isoformat() if (d := _parse_date(bill.get("due_date"))) else None),
        "place_of_supply": place,
        "lines": lines,
        "bill_total": r2(printed) if printed is not None else None,
        "computed_total": total,
        "warnings": warnings,
        "duplicate": duplicate,
    }
