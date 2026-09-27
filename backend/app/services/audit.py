"""Audit trail. Call `record` in the same session as the change, before commit, so both land or neither does."""

from datetime import date

from sqlalchemy.orm import Session, object_session

from ..models import AuditLog, Business, Expense, Invoice, Item, Party, Payment


def _v(value):
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _fields(obj, names: list[str]) -> dict:
    return {n: _v(getattr(obj, n)) for n in names}


def _line(line) -> str:
    text = f"{line.name}: {line.qty:g} {line.unit or ''} × ₹{line.rate:g}".replace("  ", " ")
    if line.discount_pct:
        text += f", {line.discount_pct:g}% off"
    return text + f", GST {line.tax_rate:g}%"


def snapshot(obj) -> dict:
    """The fields a person would care about, in readable form (names rather than ids)."""
    if isinstance(obj, Party):
        return _fields(obj, ["name", "party_type", "phone", "email", "gstin", "address", "state", "opening_balance"])
    if isinstance(obj, Item):
        return _fields(obj, ["name", "code", "hsn", "unit", "sale_price", "purchase_price", "tax_rate", "stock_qty",
                             "low_stock_alert", "track_stock"])
    if isinstance(obj, Invoice):
        snap = {
            **_fields(obj, ["number", "date", "due_date"]),
            "party": obj.party.name if obj.party else "Cash",
            **_fields(obj, ["place_of_supply", "notes"]),
            "lines": [_line(line) for line in obj.lines],
            **_fields(obj, ["total", "amount_paid"]),
        }
        if obj.type == "estimate":
            sale = object_session(obj).get(Invoice, obj.converted_to_id) if obj.converted_to_id else None
            snap["converted_to"] = sale.number if sale else None
            del snap["amount_paid"]
        return snap
    if isinstance(obj, Payment):
        return {
            "direction": obj.direction,
            "party": obj.party.name if obj.party else "Cash",
            "invoice": obj.invoice.number if obj.invoice else None,
            **_fields(obj, ["date", "amount", "mode", "reference", "notes"]),
        }
    if isinstance(obj, Expense):
        return _fields(obj, ["category", "date", "amount", "mode", "notes"])
    if isinstance(obj, Business):
        return _fields(obj, ["name", "gstin", "phone", "email", "address", "state", "sale_prefix", "estimate_prefix",
                             "purchase_prefix", "bank_details", "terms"])
    raise TypeError(f"No audit snapshot for {type(obj).__name__}")


def entity_type(obj) -> str:
    if isinstance(obj, Invoice):
        return obj.type  # sale | purchase | estimate
    return {Party: "party", Item: "item", Payment: "payment", Expense: "expense", Business: "business"}[type(obj)]


def label(obj) -> str:
    if isinstance(obj, (Party, Item, Business)):
        return obj.name
    if isinstance(obj, Invoice):
        return obj.number
    if isinstance(obj, Payment):
        who = obj.party.name if obj.party else "Cash"
        return f"₹{obj.amount:,.2f} {'from' if obj.direction == 'in' else 'to'} {who}"
    if isinstance(obj, Expense):
        return f"{obj.category} ₹{obj.amount:,.2f}"
    return str(obj.id)


def _empty(v) -> bool:
    return v is None or v == "" or v == []


def record(db: Session, business: Business, action: str, obj, before: dict | None = None) -> None:
    """Log a change. For "update" and "delete", pass `before=snapshot(obj)` taken before touching the object.

    Updates that change nothing are not logged.
    """
    # Flush first: new rows need their id, and relationships set only by foreign key need loading.
    db.flush()
    if action == "create":
        changes = {k: [None, v] for k, v in snapshot(obj).items() if not _empty(v)}
    elif action == "update":
        after = snapshot(obj)
        changes = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
        if not changes:
            return
    elif action == "delete":
        changes = {k: [v, None] for k, v in (before or {}).items() if not _empty(v)}
    else:
        raise ValueError(action)

    actor = getattr(business, "actor", None)
    db.add(
        AuditLog(
            business_id=business.id,
            user_id=actor.id if actor else None,
            user_name=actor.name if actor else "System",
            action=action,
            entity_type=entity_type(obj),
            entity_id=obj.id,
            label=label(obj)[:255],
            changes=changes,
        )
    )
