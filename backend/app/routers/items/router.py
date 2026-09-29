from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.common import run_bulk
from app.routers.items import service
from app.routers.items.schemas import ItemIn, ItemOut
from app.shared.permissions import FULL, guard, require

router = APIRouter(prefix="/items", dependencies=[guard("masters")], tags=["items"])


@router.get("", response_model=list[ItemOut])
def list_items(q: str | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return service.list_items(db, business, q)


@router.post("", response_model=ItemOut, status_code=201)
def create(data: ItemIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    item = service.create_item(db, business, data)
    db.commit()
    return item


@router.put("/{item_id}", response_model=ItemOut)
def update(item_id: int, data: ItemIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    item = service.update_item(db, business, item_id, data)
    db.commit()
    return item


@router.delete("/{item_id}", status_code=204)
def delete(item_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    service.delete_item(db, business, item_id)
    db.commit()
    return Response(status_code=204)


class ItemBulkIn(BaseModel):
    ids: list[int]
    action: Literal["update", "delete"]
    tax_rate: float | None = Field(default=None, ge=0, le=100)
    unit: str | None = None
    track_stock: bool | None = None


@router.post("/bulk")
def bulk(data: ItemBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Change GST rate, unit or stock tracking for many items, or delete them."""
    if data.action == "delete":
        require(business, "masters", FULL)
        return run_bulk(db, data.ids, lambda i: service.delete_item(db, business, i))
    changes = service.bulk_changes(tax_rate=data.tax_rate, unit=data.unit, track_stock=data.track_stock)
    return run_bulk(db, data.ids, lambda i: service.apply_changes(db, business, i, changes))
