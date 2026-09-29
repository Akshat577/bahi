from pydantic import BaseModel, Field

from app.shared.schemas import ORM


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = None
    hsn: str | None = None
    unit: str = "PCS"
    sale_price: float = Field(default=0, ge=0)
    purchase_price: float = Field(default=0, ge=0)
    tax_rate: float = Field(default=0, ge=0, le=100)
    stock_qty: float = 0
    low_stock_alert: float = Field(default=0, ge=0)
    track_stock: bool = True


class ItemOut(ItemIn, ORM):
    id: int
