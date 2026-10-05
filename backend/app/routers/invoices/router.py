from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import PayloadTooLarge
from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.common import run_bulk
from app.routers.invoices import scan
from app.routers.invoices import service as inv_svc
from app.routers.invoices.schemas import InvoiceIn, InvoiceOut, InvoiceSummary, InvoiceUpdate
from app.shared.permissions import WRITE, require
from app.shared.schemas import PaymentMode

# The rules live in service.py; this module maps them to HTTP and commits.
router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.get("", response_model=list[InvoiceSummary])
def list_invoices(
    type: str | None = None,
    party_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return inv_svc.list_invoices(
        db, business, type=type, party_id=party_id, status=status, q=q, date_from=date_from, date_to=date_to
    )


@router.post("/scan-bill")
def scan_bill(file: UploadFile = File(...), business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Read a supplier's bill (photo or PDF) into a draft purchase. Nothing is saved: the draft opens in the
    purchase form to be checked first."""
    raw = file.file.read(scan.MAX_BILL + 1)  # never hold more than the cap in memory
    if len(raw) > scan.MAX_BILL:
        raise PayloadTooLarge("The file is larger than 10 MB")
    return scan.read_bill(db, business, raw)


@router.post("", response_model=InvoiceOut, status_code=201)
def create(data: InvoiceIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv = inv_svc.create_invoice(db, business, data)
    db.commit()
    return inv


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return inv_svc.get_invoice(db, business, invoice_id)


@router.put("/{invoice_id}", response_model=InvoiceOut)
def update(
    invoice_id: int, data: InvoiceUpdate, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    inv = inv_svc.update_invoice(db, business, invoice_id, data)
    db.commit()
    return inv


@router.delete("/{invoice_id}", status_code=204)
def delete(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    inv_svc.delete_invoice(db, business, invoice_id)
    db.commit()
    return Response(status_code=204)


@router.post("/{invoice_id}/convert", response_model=InvoiceOut, status_code=201)
def convert_estimate(invoice_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    sale = inv_svc.convert_estimate(db, business, invoice_id)
    db.commit()
    return sale


class InvoiceBulkIn(BaseModel):
    ids: list[int]
    action: Literal["delete", "mark_paid", "convert"]
    paid_on: date | None = None  # payment date for mark_paid; today if empty
    mode: PaymentMode = "bank"
    account_id: int | None = None


@router.post("/bulk")
def bulk(data: InvoiceBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Delete, settle in full, or convert (estimates) many documents at once. Each one is saved on its own."""
    if data.action == "delete":
        return run_bulk(db, data.ids, lambda i: inv_svc.delete_invoice(db, business, i))
    if data.action == "convert":
        return run_bulk(db, data.ids, lambda i: inv_svc.convert_estimate(db, business, i))
    require(business, "payments", WRITE)
    paid_on = data.paid_on or date.today()
    return run_bulk(
        db, data.ids, lambda i: inv_svc.settle_invoice(db, business, i, paid_on, data.mode, data.account_id)
    )
