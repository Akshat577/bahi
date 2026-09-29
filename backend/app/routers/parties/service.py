"""Customers and suppliers: create, change, remove, and their running statement.

Opening balances sit before every entry, so changing one is refused while the books are locked.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict
from app.db.models import Business, Party
from app.db.scoping import owned
from app.routers.parties import repository
from app.routers.parties.schemas import LedgerEntry, LedgerOut, PartyIn, PartyOut
from app.shared.audit import record, snapshot
from app.shared.ledger import party_balances
from app.shared.permissions import ensure_opening_editable

DOC_KIND = {"sale": "Sale", "purchase": "Purchase", "credit_note": "Credit note", "debit_note": "Debit note"}


def to_out(party: Party, movement: float) -> PartyOut:
    out = PartyOut.model_validate(party)
    out.balance = round(party.opening_balance + movement, 2)
    return out


def with_balance(db: Session, business: Business, party: Party) -> PartyOut:
    return to_out(party, party_balances(db, business.id).get(party.id, 0))


def list_parties(db: Session, business: Business, q: str | None, party_type: str | None) -> list[PartyOut]:
    balances = party_balances(db, business.id)
    return [to_out(p, balances.get(p.id, 0)) for p in repository.search(db, business.id, q, party_type)]


def get_party(db: Session, business: Business, party_id: int) -> Party:
    return owned(db, Party, party_id, business, "Party")


def create_party(db: Session, business: Business, data: PartyIn) -> Party:
    ensure_opening_editable(business, 0, data.opening_balance)
    party = Party(business_id=business.id, **data.model_dump())
    db.add(party)
    record(db, business, "create", party)
    db.flush()
    return party


def update_party(db: Session, business: Business, party_id: int, data: PartyIn) -> Party:
    party = get_party(db, business, party_id)
    ensure_opening_editable(business, party.opening_balance, data.opening_balance)
    before = snapshot(party)
    for k, v in data.model_dump().items():
        setattr(party, k, v)
    record(db, business, "update", party, before)
    db.flush()
    return party


def delete_party(db: Session, business: Business, party_id: int) -> None:
    party = get_party(db, business, party_id)
    if repository.has_transactions(db, party.id):
        raise Conflict("This party has transactions. Delete those first.")
    ensure_opening_editable(business, party.opening_balance, 0)
    record(db, business, "delete", party, snapshot(party))
    db.delete(party)


def mark_reminded(db: Session, business: Business, party_id: int) -> Party:
    """Record that a payment reminder was just sent, so the aging report can show when."""
    party = get_party(db, business, party_id)
    party.last_reminded_at = datetime.now(UTC).replace(tzinfo=None)
    return party


def statement(db: Session, business: Business, party_id: int) -> LedgerOut:
    """Every document, payment and journal line for the party, in date order, with a running balance."""
    party = get_party(db, business, party_id)
    rows = []  # (date, created_at, kind, ref, invoice_id, debit, credit)
    for inv in repository.documents(db, party.id):
        if inv.type in ("sale", "debit_note"):
            rows.append((inv.date, inv.created_at, DOC_KIND[inv.type], inv.number, inv.id, inv.total, 0))
        else:
            rows.append((inv.date, inv.created_at, DOC_KIND[inv.type], inv.number, inv.id, 0, inv.total))
    for p in repository.payments(db, party.id):
        ref = p.invoice.number if p.invoice else p.reference
        if p.direction == "in":
            rows.append((p.date, p.created_at, "Payment in", ref, p.invoice_id, 0, p.amount))
        else:
            rows.append((p.date, p.created_at, "Payment out", ref, p.invoice_id, p.amount, 0))
    for line in repository.journal_lines(db, party.id):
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
    return LedgerOut(party=to_out(party, running - party.opening_balance), entries=entries, closing_balance=running)


def bulk_changes(party_type: str | None, state: str | None) -> dict:
    if party_type is None and not state:
        raise BadRequest("Choose a new type or state")
    return {k: v for k, v in (("party_type", party_type), ("state", state)) if v}


def apply_changes(db: Session, business: Business, party_id: int, changes: dict) -> Party:
    p = get_party(db, business, party_id)
    fields = {k: getattr(p, k) for k in PartyIn.model_fields}
    return update_party(db, business, party_id, PartyIn(**{**fields, **changes}))
