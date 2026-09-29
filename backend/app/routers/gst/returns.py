"""GST return workflows: validating a month, storing an uploaded GSTR-2B, and acting on its differences.

The return formats and matching rules themselves are in service.py.
"""

import json

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.db.models import Business, GstrImport, Invoice, Party
from app.db.scoping import owned
from app.routers.gst import repository
from app.routers.gst.service import parse_2b, reconcile_2b
from app.routers.invoices import service as inv_svc
from app.routers.invoices.schemas import InvoiceIn
from app.shared.audit import record, snapshot
from app.shared.permissions import WRITE, ensure_open, require
from app.shared.states import state_for_code

MAX_2B = 20 * 1024 * 1024


def parse_month(month: str) -> tuple[int, int]:
    try:
        year, m = (int(x) for x in month.split("-"))
        assert 1 <= m <= 12
        return year, m
    except (ValueError, AssertionError):
        raise BadRequest("month must look like 2026-04")


def get_import(db: Session, business: Business, import_id: int) -> GstrImport:
    return owned(db, GstrImport, import_id, business, "GSTR-2B import")


def import_2b(db: Session, business: Business, raw: bytes, filename: str | None) -> GstrImport:
    try:
        data = json.loads(raw)
        kind, period, docs = parse_2b(data)
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
        raise BadRequest(
            "This isn't a GSTR-2B JSON file. Download it from the GST portal: Returns → GSTR-2B → Download JSON."
        )
    if not docs:
        raise BadRequest("No supplier invoices were found in this file")
    gstin = (data.get("data", data).get("gstin") or "").upper()
    if business.gstin and gstin and gstin != business.gstin.upper():
        raise BadRequest(f"This file is for GSTIN {gstin}, not yours ({business.gstin})")
    imp = GstrImport(
        business_id=business.id,
        kind=kind,
        period=period,
        filename=(filename or "gstr2b.json")[:255],
        docs=docs,
        uploaded_by=business.actor.name,
    )
    db.add(imp)
    db.flush()
    return imp


def list_imports(db: Session, business: Business) -> list[dict]:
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
        for i in repository.imports(db, business.id)
    ]


def reconciliation(db: Session, business: Business, import_id: int) -> dict:
    imp = get_import(db, business, import_id)
    return {
        "id": imp.id,
        "kind": imp.kind,
        "filename": imp.filename,
        **reconcile_2b(db, business, imp.period, imp.docs),
    }


def delete_import(db: Session, business: Business, import_id: int) -> None:
    db.delete(get_import(db, business, import_id))


def _doc(imp: GstrImport, key: str) -> dict:
    doc = next((d for d in imp.docs if d["key"] == key), None)
    if doc is None:
        raise NotFound("Document not found in this file")
    return doc


def create_bill(db: Session, business: Business, import_id: int, key: str) -> Invoice:
    """Book a supplier invoice that's in 2B but missing from the books, one line per GST rate. A supplier not
    yet in parties is added, in the same transaction as the bill."""
    doc = _doc(get_import(db, business, import_id), key)
    if doc["kind"] != "invoice":
        raise BadRequest("Only invoices can be created from 2B; record credit/debit notes by hand")
    if not doc["date"] or not doc["number"]:
        raise BadRequest("This document has no readable number or date in the 2B file")
    party = repository.supplier_by_gstin(db, business.id, doc["ctin"])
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
    return inv_svc.create_invoice(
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


def accept_probable(db: Session, business: Business, import_id: int, key: str, invoice_id: int) -> Invoice:
    """Confirm a probable match by renumbering our bill to the supplier's invoice number."""
    doc = _doc(get_import(db, business, import_id), key)
    inv = owned(db, Invoice, invoice_id, business, "Invoice")
    require(business, inv_svc.area_for(inv.type), WRITE)
    ensure_open(business, inv.date)
    if inv_svc.number_taken(db, business, inv.type, doc["number"], exclude_id=inv.id):
        raise Conflict(f"Another bill already uses number {doc['number']}")
    before = snapshot(inv)
    inv.number = doc["number"]
    record(db, business, "update", inv, before)
    return inv
