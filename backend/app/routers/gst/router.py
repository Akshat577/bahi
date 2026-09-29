from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, PayloadTooLarge
from app.core.security import get_business
from app.db.models import Business
from app.db.session import get_db
from app.routers.gst import returns
from app.routers.gst import service as gstr
from app.shared.permissions import guard

router = APIRouter(prefix="/gst", dependencies=[guard("gst")], tags=["gst"])


@router.get("/gstr1")
def gstr1(month: str, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    year, m = returns.parse_month(month)
    return gstr.gstr1(db, business, year, m)


@router.get("/gstr1/download")
def gstr1_download(month: str, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    if not business.gstin:
        raise BadRequest("Add your GSTIN in Settings first")
    year, m = returns.parse_month(month)
    data = gstr.gstr1(db, business, year, m)["json"]
    name = f"GSTR1_{business.gstin}_{data['fp']}.json"
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- GSTR-2B ---


@router.post("/2b/import", status_code=201)
def import_2b(file: UploadFile = File(...), business: Business = Depends(get_business), db: Session = Depends(get_db)):
    raw = file.file.read(returns.MAX_2B + 1)
    if len(raw) > returns.MAX_2B:
        raise PayloadTooLarge("File is larger than 20 MB")
    imp = returns.import_2b(db, business, raw, file.filename)
    db.commit()
    return {"id": imp.id, "kind": imp.kind, "period": imp.period, "documents": len(imp.docs)}


@router.get("/2b")
def list_imports(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return returns.list_imports(db, business)


@router.get("/2b/{import_id}")
def reconcile(import_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return returns.reconciliation(db, business, import_id)


@router.delete("/2b/{import_id}", status_code=204)
def delete_import(import_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    returns.delete_import(db, business, import_id)
    db.commit()
    return Response(status_code=204)


class DocRef(BaseModel):
    key: str


@router.post("/2b/{import_id}/create-bill", status_code=201)
def create_bill(
    import_id: int, data: DocRef, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    """Book a supplier invoice that's in 2B but missing from the books, one line per GST rate."""
    inv = returns.create_bill(db, business, import_id, data.key)
    db.commit()  # the new supplier and the bill are saved together, or neither is
    return {"invoice_id": inv.id, "total": inv.total}


class AcceptIn(BaseModel):
    key: str
    invoice_id: int


@router.post("/2b/{import_id}/accept")
def accept_probable(
    import_id: int, data: AcceptIn, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    """Confirm a probable match by renumbering our bill to the supplier's invoice number."""
    inv = returns.accept_probable(db, business, import_id, data.key, data.invoice_id)
    db.commit()
    return {"invoice_id": inv.id, "number": inv.number}
