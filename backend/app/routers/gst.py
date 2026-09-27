import json

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business, GstrImport, Invoice, Party
from ..schemas import InvoiceIn
from ..security import get_business
from ..services import gstr
from ..services import invoices as inv_svc
from ..services.audit import record, snapshot
from ..services.permissions import WRITE, ensure_open, guard, require
from ..services.states import state_for_code
from .common import owned

router = APIRouter(prefix="/gst", dependencies=[guard("gst")], tags=["gst"])


def _month(month: str) -> tuple[int, int]:
    try:
        year, m = (int(x) for x in month.split("-"))
        assert 1 <= m <= 12
        return year, m
    except (ValueError, AssertionError):
        raise HTTPException(400, "month must look like 2026-04")


@router.get("/gstr1")
def gstr1(month: str, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    year, m = _month(month)
    return gstr.gstr1(db, business, year, m)


@router.get("/gstr1/download")
def gstr1_download(month: str, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    if not business.gstin:
        raise HTTPException(400, "Add your GSTIN in Settings first")
    year, m = _month(month)
    data = gstr.gstr1(db, business, year, m)["json"]
    name = f"GSTR1_{business.gstin}_{data['fp']}.json"
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- GSTR-2B ---


def _load(db: Session, business: Business, import_id: int) -> GstrImport:
    return owned(db, GstrImport, import_id, business, "GSTR-2B import")


MAX_2B = 20 * 1024 * 1024


@router.post("/2b/import", status_code=201)
def import_2b(file: UploadFile = File(...), business: Business = Depends(get_business), db: Session = Depends(get_db)):
    raw = file.file.read(MAX_2B + 1)
    if len(raw) > MAX_2B:
        raise HTTPException(413, "File is larger than 20 MB")
    try:
        data = json.loads(raw)
        kind, period, docs = gstr.parse_2b(data)
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
        raise HTTPException(
            400, "This isn't a GSTR-2B JSON file. Download it from the GST portal: Returns → GSTR-2B → Download JSON."
        )
    if not docs:
        raise HTTPException(400, "No supplier invoices were found in this file")
    gstin = (data.get("data", data).get("gstin") or "").upper()
    if business.gstin and gstin and gstin != business.gstin.upper():
        raise HTTPException(400, f"This file is for GSTIN {gstin}, not yours ({business.gstin})")
    imp = GstrImport(
        business_id=business.id,
        kind=kind,
        period=period,
        filename=(file.filename or "gstr2b.json")[:255],
        docs=docs,
        uploaded_by=business.actor.name,
    )
    db.add(imp)
    db.commit()
    return {"id": imp.id, "kind": kind, "period": period, "documents": len(docs)}


@router.get("/2b")
def list_imports(business: Business = Depends(get_business), db: Session = Depends(get_db)):
    rows = db.scalars(select(GstrImport).where(GstrImport.business_id == business.id).order_by(GstrImport.id.desc()))
    return [
        {
            "id": i.id,
            "kind": i.kind,
            "period": i.period,
            "filename": i.filename,
            "documents": len(i.docs),
            "uploaded_by": i.uploaded_by,
            "created_at": i.created_at.isoformat() + "Z",
        }
        for i in rows
    ]


@router.get("/2b/{import_id}")
def reconcile(import_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    imp = _load(db, business, import_id)
    return {
        "id": imp.id,
        "kind": imp.kind,
        "filename": imp.filename,
        **gstr.reconcile_2b(db, business, imp.period, imp.docs),
    }


@router.delete("/2b/{import_id}", status_code=204)
def delete_import(import_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    db.delete(_load(db, business, import_id))
    db.commit()
    return Response(status_code=204)


class DocRef(BaseModel):
    key: str


def _doc(imp: GstrImport, key: str) -> dict:
    doc = next((d for d in imp.docs if d["key"] == key), None)
    if doc is None:
        raise HTTPException(404, "Document not found in this file")
    return doc


@router.post("/2b/{import_id}/create-bill", status_code=201)
def create_bill(
    import_id: int, data: DocRef, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    """Book a supplier invoice that's in 2B but missing from the books, one line per GST rate."""
    doc = _doc(_load(db, business, import_id), data.key)
    if doc["kind"] != "invoice":
        raise HTTPException(400, "Only invoices can be created from 2B; record credit/debit notes by hand")
    if not doc["date"] or not doc["number"]:
        raise HTTPException(400, "This document has no readable number or date in the 2B file")
    party = db.scalar(select(Party).where(Party.business_id == business.id, Party.gstin == doc["ctin"]))
    if party is None:
        party = Party(
            business_id=business.id,
            name=doc["trade_name"] or doc["ctin"],
            party_type="supplier",
            gstin=doc["ctin"],
            state=state_for_code(doc["ctin"][:2]),
        )
        db.add(party)
        record(db, business, "create", party)
    interstate = doc["igst"] > 0
    lines = [
        {"name": f"Purchase as per GSTR-2B ({rate}% GST)", "qty": 1, "rate": taxable, "tax_rate": float(rate)}
        for rate, taxable in doc["rates"].items()
        if taxable
    ]
    inv = inv_svc.create_invoice(
        db,
        business,
        InvoiceIn(
            type="purchase",
            number=doc["number"],
            date=doc["date"],
            party_id=party.id,
            place_of_supply=party.state if interstate else business.state,
            notes=f"Created from GSTR-2B ({doc['number']})",
            lines=lines,
        ),
    )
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
    doc = _doc(_load(db, business, import_id), data.key)
    inv = owned(db, Invoice, data.invoice_id, business, "Invoice")
    require(business, inv_svc.area_for(inv.type), WRITE)
    ensure_open(business, inv.date)
    if inv_svc.number_taken(db, business, inv.type, doc["number"], exclude_id=inv.id):
        raise HTTPException(409, f"Another bill already uses number {doc['number']}")
    before = snapshot(inv)
    inv.number = doc["number"]
    record(db, business, "update", inv, before)
    db.commit()
    return {"invoice_id": inv.id, "number": inv.number}
