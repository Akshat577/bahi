"""Products and services: create, change, remove.

Like every write service: audit log, flush, never commit. The router commits.
"""

from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.db.models import Business, Item
from app.db.scoping import owned
from app.routers.items import repository
from app.routers.items.schemas import ItemIn
from app.shared.audit import record, snapshot

BULK_FIELDS = ("tax_rate", "unit", "track_stock")


def list_items(db: Session, business: Business, q: str | None) -> list[Item]:
    return repository.search(db, business.id, q)


def create_item(db: Session, business: Business, data: ItemIn) -> Item:
    item = Item(business_id=business.id, **data.model_dump())
    db.add(item)
    record(db, business, "create", item)
    db.flush()
    return item


def update_item(db: Session, business: Business, item_id: int, data: ItemIn) -> Item:
    item = owned(db, Item, item_id, business, "Item")
    before = snapshot(item)
    for k, v in data.model_dump().items():
        setattr(item, k, v)
    record(db, business, "update", item, before)
    db.flush()
    return item


def delete_item(db: Session, business: Business, item_id: int) -> None:
    # Past invoice lines keep their own copy of name/rate/tax, so deleting the item is safe.
    item = owned(db, Item, item_id, business, "Item")
    record(db, business, "delete", item, snapshot(item))
    db.delete(item)


def bulk_changes(**values) -> dict:
    """The fields a bulk update sets: only those given."""
    changes = {k: v for k, v in values.items() if k in BULK_FIELDS and v is not None}
    if not changes:
        raise BadRequest("Choose a new GST rate, unit or stock setting")
    return changes


def apply_changes(db: Session, business: Business, item_id: int, changes: dict) -> Item:
    item = owned(db, Item, item_id, business, "Item")
    return update_item(
        db, business, item_id, ItemIn(**{**{k: getattr(item, k) for k in ItemIn.model_fields}, **changes})
    )
