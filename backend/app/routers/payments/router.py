from datetime import date

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.common import run_bulk
from app.routers.payments import service as pay_svc
from app.routers.payments.schemas import PaymentIn, PaymentOut
from app.shared.permissions import FULL, guard, require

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
    return pay_svc.list_payments(
        db, business, direction=direction, party_id=party_id, date_from=date_from, date_to=date_to
    )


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
