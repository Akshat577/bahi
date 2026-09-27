from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Account, Business, JournalEntry, JournalLine, Party
from ..schemas import JournalIn, JournalOut
from ..security import get_business
from ..services.permissions import ensure_open, ensure_opening_editable, guard
from ..services.audit import record, snapshot
from ..services.gst import r2
from .common import in_range, owned

router = APIRouter(prefix="/journals", dependencies=[guard("accounting")], tags=["accounting"])


def _lines(db: Session, business: Business, data: JournalIn) -> list[JournalLine]:
    lines = []
    for i, line in enumerate(data.lines, start=1):
        if (line.debit > 0) == (line.credit > 0):
            raise HTTPException(400, f"Line {i}: enter either a debit or a credit")
        account = owned(db, Account, line.account_id, business, "Account")
        party = owned(db, Party, line.party_id, business, "Party")
        if account.subtype in ("receivable", "payable") and party is None:
            raise HTTPException(400, f"Line {i}: pick the party for {account.name}")
        if party is not None and account.subtype not in ("receivable", "payable"):
            raise HTTPException(400, f"Line {i}: a party can only be set on Sundry Debtors or Creditors")
        lines.append(JournalLine(account=account, party=party, debit=r2(line.debit), credit=r2(line.credit)))
    debit, credit = r2(sum(l.debit for l in lines)), r2(sum(l.credit for l in lines))
    if abs(debit - credit) >= 0.005:
        raise HTTPException(400, f"Debits (₹{debit:,.2f}) and credits (₹{credit:,.2f}) must be equal")
    return lines


def _load(db: Session, business: Business, entry_id: int) -> JournalEntry:
    return owned(db, JournalEntry, entry_id, business, "Journal entry")


@router.get("", response_model=list[JournalOut])
def list_journals(
    date_from: date | None = None,
    date_to: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(JournalEntry)
        .options(selectinload(JournalEntry.lines).selectinload(JournalLine.account),
                 selectinload(JournalEntry.lines).selectinload(JournalLine.party))
        .where(JournalEntry.business_id == business.id, *in_range(JournalEntry.date, date_from, date_to))
        .order_by(JournalEntry.date.desc(), JournalEntry.id.desc())
    ).all()


@router.post("", response_model=JournalOut, status_code=201)
def create(data: JournalIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    ensure_open(business, data.date)
    lines = _lines(db, business, data)
    entry = JournalEntry(
        business_id=business.id, number=f"JV-{business.next_journal_no}", date=data.date, narration=data.narration
    )
    business.next_journal_no += 1
    entry.lines = lines
    db.add(entry)
    record(db, business, "create", entry)
    db.commit()
    return entry


@router.get("/{entry_id}", response_model=JournalOut)
def get(entry_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _load(db, business, entry_id)


@router.put("/{entry_id}", response_model=JournalOut)
def update(entry_id: int, data: JournalIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    entry = _load(db, business, entry_id)
    ensure_open(business, entry.date, data.date)
    before = snapshot(entry)
    entry.lines = _lines(db, business, data)
    entry.date = data.date
    entry.narration = data.narration
    record(db, business, "update", entry, before)
    db.commit()
    return entry


@router.delete("/{entry_id}", status_code=204)
def delete(entry_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    entry = _load(db, business, entry_id)
    ensure_open(business, entry.date)
    record(db, business, "delete", entry, snapshot(entry))
    db.delete(entry)
    db.commit()
    return Response(status_code=204)
