"""Manual journal vouchers. Checks, audit, flush; the caller commits."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Account, Business, JournalEntry, JournalLine, Party
from ..schemas import JournalIn
from . import banklinks
from .audit import record, snapshot
from .gst import r2
from .numbering import lock_counters
from .ownership import owned
from .permissions import FULL, WRITE, ensure_open, require


def build_lines(db: Session, business: Business, data: JournalIn) -> list[JournalLine]:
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


def create_journal(db: Session, business: Business, data: JournalIn) -> JournalEntry:
    require(business, "accounting", WRITE)
    ensure_open(business, data.date)
    lines = build_lines(db, business, data)
    lock_counters(db, business)
    entry = JournalEntry(
        business_id=business.id, number=f"JV-{business.next_journal_no}", date=data.date, narration=data.narration
    )
    business.next_journal_no += 1
    entry.lines = lines
    db.add(entry)
    record(db, business, "create", entry)
    return entry


def update_journal(db: Session, business: Business, entry_id: int, data: JournalIn) -> JournalEntry:
    require(business, "accounting", WRITE)
    entry = owned(db, JournalEntry, entry_id, business, "Journal entry")
    ensure_open(business, entry.date, data.date)
    before = snapshot(entry)
    entry.lines = build_lines(db, business, data)
    entry.date = data.date
    entry.narration = data.narration
    db.flush()
    after = snapshot(entry)
    if (before["lines"], before["date"]) != (after["lines"], after["date"]):
        banklinks.unlink(db, "journal", entry.id)
    record(db, business, "update", entry, before)
    return entry


def delete_journal(db: Session, business: Business, entry_id: int) -> None:
    require(business, "accounting", FULL)
    entry = owned(db, JournalEntry, entry_id, business, "Journal entry")
    ensure_open(business, entry.date)
    record(db, business, "delete", entry, snapshot(entry))
    banklinks.unlink(db, "journal", entry.id)
    db.delete(entry)
