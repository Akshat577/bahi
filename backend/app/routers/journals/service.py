"""Manual journal vouchers. Checks, audit, flush; the caller commits."""

from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.db.models import Account, Business, JournalEntry, JournalLine, Party
from app.db.scoping import owned
from app.routers.journals import repository
from app.routers.journals.schemas import JournalIn
from app.shared import banklinks
from app.shared.audit import record, snapshot
from app.shared.gst import r2
from app.shared.numbering import lock_counters
from app.shared.permissions import FULL, WRITE, ensure_open, require


def build_lines(db: Session, business: Business, data: JournalIn) -> list[JournalLine]:
    lines = []
    for i, line in enumerate(data.lines, start=1):
        if (line.debit > 0) == (line.credit > 0):
            raise BadRequest(f"Line {i}: enter either a debit or a credit")
        account = owned(db, Account, line.account_id, business, "Account")
        party = owned(db, Party, line.party_id, business, "Party")
        if account.subtype in ("receivable", "payable") and party is None:
            raise BadRequest(f"Line {i}: pick the party for {account.name}")
        if party is not None and account.subtype not in ("receivable", "payable"):
            raise BadRequest(f"Line {i}: a party can only be set on Sundry Debtors or Creditors")
        lines.append(JournalLine(account=account, party=party, debit=r2(line.debit), credit=r2(line.credit)))
    debit, credit = r2(sum(l.debit for l in lines)), r2(sum(l.credit for l in lines))
    if abs(debit - credit) >= 0.005:
        raise BadRequest(f"Debits (₹{debit:,.2f}) and credits (₹{credit:,.2f}) must be equal")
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


def list_journals(db: Session, business: Business, date_from: date | None, date_to: date | None) -> list[JournalEntry]:
    return repository.search(db, business.id, date_from=date_from, date_to=date_to)


def get_journal(db: Session, business: Business, entry_id: int) -> JournalEntry:
    return owned(db, JournalEntry, entry_id, business, "Journal entry")
