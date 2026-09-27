from datetime import date

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Business, Payment
from ..schemas import PaymentIn, PaymentOut
from ..security import get_business
from ..services import payments as pay_svc
from ..services.permissions import FULL, guard, require
from .common import in_range, run_bulk

router = APIRouter(prefix="/payments", dependencies=[guard("payments")], tags=["payments"])


@router.get("", response_model=list[PaymentOut])
def list_payments(
    direction: str | None = None,
    party_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Payment)
        .options(selectinload(Payment.party), selectinload(Payment.invoice), selectinload(Payment.account))
        .where(Payment.business_id == business.id, *in_range(Payment.date, date_from, date_to))
        .order_by(Payment.date.desc(), Payment.id.desc())
    )
    if direction:
        stmt = stmt.where(Payment.direction == direction)
    if party_id:
        stmt = stmt.where(Payment.party_id == party_id)
    return db.scalars(stmt).all()


@router.post("", response_model=PaymentOut, status_code=201)
def create(data: PaymentIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    payment = pay_svc.create_payment(db, business, data)
    db.commit()
    db.refresh(payment)
    return payment


@router.delete("/{payment_id}", status_code=204)
def delete(payment_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    pay_svc.delete_payment(db, business, payment_id)
    db.commit()
    return Response(status_code=204)


class PaymentBulkIn(BaseModel):
    ids: list[int]


@router.post("/bulk-delete")
def bulk_delete(data: PaymentBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    require(business, "payments", FULL)
    return run_bulk(db, data.ids, lambda i: pay_svc.delete_payment(db, business, i))
