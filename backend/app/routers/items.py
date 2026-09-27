from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business, Item
from ..schemas import ItemIn, ItemOut
from ..security import get_business
from ..services.permissions import ensure_open, ensure_opening_editable, guard
from ..services.audit import record, snapshot
from .common import owned

router = APIRouter(prefix="/items", dependencies=[guard("masters")], tags=["items"])


@router.get("", response_model=list[ItemOut])
def list_items(q: str | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    stmt = select(Item).where(Item.business_id == business.id).order_by(Item.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Item.name.ilike(like) | Item.code.ilike(like) | Item.hsn.ilike(like))
    return db.scalars(stmt).all()


@router.post("", response_model=ItemOut, status_code=201)
def create(data: ItemIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    item = Item(business_id=business.id, **data.model_dump())
    db.add(item)
    record(db, business, "create", item)
    db.commit()
    return item


@router.put("/{item_id}", response_model=ItemOut)
def update(item_id: int, data: ItemIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    item = owned(db, Item, item_id, business, "Item")
    before = snapshot(item)
    for k, v in data.model_dump().items():
        setattr(item, k, v)
    record(db, business, "update", item, before)
    db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def delete(item_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    # Past invoice lines keep their own copy of name/rate/tax, so deleting the item is safe.
    item = owned(db, Item, item_id, business, "Item")
    record(db, business, "delete", item, snapshot(item))
    db.delete(item)
    db.commit()
    return Response(status_code=204)
