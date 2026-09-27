from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Business, Invoice, JournalEntry, JournalLine, Party, Payment
from ..schemas import LedgerEntry, LedgerOut, PartyIn, PartyOut
from ..security import get_business
from ..services.audit import record, snapshot
from ..services.ledger import party_balances
from ..services.permissions import FULL, ensure_opening_editable, guard, require
from .common import owned, run_bulk

router = APIRouter(prefix="/parties", dependencies=[guard("masters")], tags=["parties"])


def _out(party: Party, movement: float) -> PartyOut:
    out = PartyOut.model_validate(party)
    out.balance = round(party.opening_balance + movement, 2)
    return out


@router.get("", response_model=list[PartyOut])
def list_parties(
    q: str | None = None,
    party_type: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = select(Party).where(Party.business_id == business.id).order_by(Party.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Party.name.ilike(like) | Party.phone.ilike(like) | Party.gstin.ilike(like))
    if party_type:
        stmt = stmt.where(Party.party_type == party_type)
    balances = party_balances(db, business.id)
    return [_out(p, balances.get(p.id, 0)) for p in db.scalars(stmt)]


@router.post("", response_model=PartyOut, status_code=201)
def create(data: PartyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    ensure_opening_editable(business, 0, data.opening_balance)
    party = Party(business_id=business.id, **data.model_dump())
    db.add(party)
    record(db, business, "create", party)
    db.commit()
    return _out(party, 0)


@router.get("/{party_id}", response_model=PartyOut)
def get(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = owned(db, Party, party_id, business, "Party")
    return _out(party, party_balances(db, business.id).get(party.id, 0))


@router.put("/{party_id}", response_model=PartyOut)
def update(party_id: int, data: PartyIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = owned(db, Party, party_id, business, "Party")
    ensure_opening_editable(business, party.opening_balance, data.opening_balance)
    before = snapshot(party)
    for k, v in data.model_dump().items():
        setattr(party, k, v)
    record(db, business, "update", party, before)
    db.commit()
    return _out(party, party_balances(db, business.id).get(party.id, 0))


@router.delete("/{party_id}", status_code=204)
def delete(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = owned(db, Party, party_id, business, "Party")
    used = (
        db.scalar(select(Invoice.id).where(Invoice.party_id == party.id).limit(1))
        or db.scalar(select(Payment.id).where(Payment.party_id == party.id).limit(1))
        or db.scalar(select(JournalLine.id).where(JournalLine.party_id == party.id).limit(1))
    )
    if used:
        raise HTTPException(409, "This party has transactions. Delete those first.")
    ensure_opening_editable(business, party.opening_balance, 0)
    record(db, business, "delete", party, snapshot(party))
    db.delete(party)
    db.commit()
    return Response(status_code=204)


@router.get("/{party_id}/ledger", response_model=LedgerOut)
def ledger(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    party = owned(db, Party, party_id, business, "Party")
    rows = []  # (date, created_at, kind, ref, invoice_id, debit, credit)
    for inv in db.scalars(select(Invoice).where(Invoice.party_id == party.id, Invoice.type != "estimate")):
        kind = {"sale": "Sale", "purchase": "Purchase", "credit_note": "Credit note", "debit_note": "Debit note"}[
            inv.type
        ]
        if inv.type in ("sale", "debit_note"):
            rows.append((inv.date, inv.created_at, kind, inv.number, inv.id, inv.total, 0))
        else:
            rows.append((inv.date, inv.created_at, kind, inv.number, inv.id, 0, inv.total))
    for p in db.scalars(select(Payment).where(Payment.party_id == party.id)):
        ref = p.invoice.number if p.invoice else p.reference
        if p.direction == "in":
            rows.append((p.date, p.created_at, "Payment in", ref, p.invoice_id, 0, p.amount))
        else:
            rows.append((p.date, p.created_at, "Payment out", ref, p.invoice_id, p.amount, 0))
    for line in db.scalars(select(JournalLine).join(JournalEntry).where(JournalLine.party_id == party.id)):
        j = line.entry
        rows.append((j.date, j.created_at, "Journal", j.number, None, line.debit, line.credit))
    rows.sort(key=lambda r: (r[0], r[1]))

    running = party.opening_balance
    entries = []
    if party.opening_balance:
        entries.append(LedgerEntry(date=party.created_at.date(), kind="Opening balance", ref=None, balance=running))
    for d, _, kind, ref, invoice_id, debit, credit in rows:
        running = round(running + debit - credit, 2)
        entries.append(
            LedgerEntry(date=d, kind=kind, ref=ref, invoice_id=invoice_id, debit=debit, credit=credit, balance=running)
        )
    return LedgerOut(party=_out(party, running - party.opening_balance), entries=entries, closing_balance=running)


@router.post("/{party_id}/reminded", response_model=PartyOut)
def mark_reminded(party_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Record that a payment reminder was just sent, so the aging report can show when."""
    party = owned(db, Party, party_id, business, "Party")
    party.last_reminded_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    return _out(party, party_balances(db, business.id).get(party.id, 0))


class PartyBulkIn(BaseModel):
    ids: list[int]
    action: Literal["update", "delete"]
    party_type: Literal["customer", "supplier"] | None = None
    state: str | None = None


@router.post("/bulk")
def bulk(data: PartyBulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Change type or state for many parties, or delete them. Parties with transactions are refused one by one."""
    if data.action == "delete":
        require(business, "masters", FULL)
        return run_bulk(db, data.ids, lambda i: delete(i, business, db))
    if data.party_type is None and not data.state:
        raise HTTPException(400, "Choose a new type or state")

    def change(party_id: int):
        p = owned(db, Party, party_id, business, "Party")
        fields = {k: getattr(p, k) for k in PartyIn.model_fields}
        update(
            party_id,
            PartyIn(
                **{
                    **fields,
                    **({"party_type": data.party_type} if data.party_type else {}),
                    **({"state": data.state} if data.state else {}),
                }
            ),
            business,
            db,
        )

    return run_bulk(db, data.ids, change)
