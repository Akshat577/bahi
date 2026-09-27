from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account, BankLine, BankStatement, Business, Expense, JournalEntry, Payment
from ..security import get_business
from ..services import ai, reconcile
from ..services.bank_import import ImportError_, fingerprint, parse
from ..services.permissions import guard
from ..services.ratelimit import STATEMENT_IMPORT
from .common import owned, run_bulk

router = APIRouter(prefix="/bank", dependencies=[guard("banking")], tags=["banking"])

MAX_UPLOAD = 15 * 1024 * 1024


def _money_account(db: Session, business: Business, account_id: int) -> Account:
    account = owned(db, Account, account_id, business, "Account")
    if account.subtype not in ("cash", "bank"):
        raise HTTPException(400, f"{account.name} is not a cash or bank account")
    return account


def _line(db: Session, business: Business, line_id: int) -> BankLine:
    return owned(db, BankLine, line_id, business, "Statement line")


def _match_label(db: Session, line: BankLine) -> str | None:
    if not line.match_id:
        return None
    if line.match_type == "payment":
        p = db.get(Payment, line.match_id)
        return p and f"{'Receipt from' if p.direction == 'in' else 'Payment to'} {p.party_name}"
    if line.match_type == "expense":
        e = db.get(Expense, line.match_id)
        return e and f"Expense: {e.category}"
    j = db.get(JournalEntry, line.match_id)
    return j and f"{j.number}: {j.narration or 'Journal'}"


def _out(db: Session, line: BankLine) -> dict:
    return {
        "id": line.id,
        "statement_id": line.statement_id,
        "account_id": line.account_id,
        "date": line.date,
        "description": line.description,
        "reference": line.reference,
        "amount": line.amount,
        "balance": line.balance,
        "status": line.status,
        "match_type": line.match_type,
        "match_id": line.match_id,
        "match_label": _match_label(db, line),
        "suggestion": line.suggestion,
    }


@router.get("/status")
def status():
    return {"ai_available": ai.available()}


@router.post("/import", status_code=201)
def import_statement(
    account_id: int = Form(...),
    file: UploadFile = File(...),
    use_ai: bool = Form(True),
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    # A plain `def`: FastAPI runs it in a worker thread, so a slow AI read doesn't freeze other requests.
    account = _money_account(db, business, account_id)
    STATEMENT_IMPORT.hit(f"business:{business.id}")
    content = file.file.read(MAX_UPLOAD + 1)  # never hold more than the cap in memory
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "File is larger than 15 MB")
    try:
        parsed = parse(file.filename or "statement.csv", content)
    except ImportError_ as e:
        raise HTTPException(400, str(e)) from e

    existing = set(db.scalars(select(BankLine.fingerprint).where(BankLine.account_id == account.id)))
    seen: Counter = Counter()
    statement = BankStatement(
        business_id=business.id,
        account_id=account.id,
        filename=(file.filename or "statement")[:255],
        source=parsed.source,
        period_from=min(r.date for r in parsed.rows),
        period_to=max(r.date for r in parsed.rows),
        closing_balance=parsed.closing_balance,
        uploaded_by=business.actor.name,
    )
    new_lines, duplicates = [], 0
    for row in parsed.rows:
        key = (row.date, row.amount, row.description, row.balance)
        seen[key] += 1
        fp = fingerprint(account.id, row, seen[key])
        if fp in existing:
            duplicates += 1
            continue
        existing.add(fp)
        new_lines.append(
            BankLine(
                business_id=business.id,
                account_id=account.id,
                date=row.date,
                description=row.description[:2000],
                reference=(row.reference or "")[:100] or None,
                amount=row.amount,
                balance=row.balance,
                fingerprint=fp,
            )
        )
    if not new_lines:
        raise HTTPException(409, f"All {duplicates} rows in this file were already imported")
    statement.lines = new_lines
    db.add(statement)
    db.flush()
    matched = reconcile.auto_match(db, business, new_lines)
    counts = reconcile.suggest(db, business, new_lines, use_ai=use_ai)
    db.commit()
    return {
        "statement_id": statement.id,
        "imported": len(new_lines),
        "duplicates": duplicates,
        "matched": matched,
        "suggested": counts,
        "read_with_ai": parsed.used_ai,
        "ai_available": ai.available(),
        "warnings": parsed.warnings[:20],
        "period_from": statement.period_from,
        "period_to": statement.period_to,
    }


@router.get("/statements")
def list_statements(
    account_id: int | None = None, business: Business = Depends(get_business), db: Session = Depends(get_db)
):
    stmt = select(BankStatement).where(BankStatement.business_id == business.id).order_by(BankStatement.id.desc())
    if account_id:
        stmt = stmt.where(BankStatement.account_id == account_id)
    out = []
    for s in db.scalars(stmt):
        counts = Counter(l.status for l in s.lines)
        out.append(
            {
                "id": s.id,
                "account_id": s.account_id,
                "filename": s.filename,
                "source": s.source,
                "period_from": s.period_from,
                "period_to": s.period_to,
                "closing_balance": s.closing_balance,
                "uploaded_by": s.uploaded_by,
                "created_at": s.created_at.isoformat() + "Z",
                "lines": len(s.lines),
                "counts": dict(counts),
            }
        )
    return out


@router.delete("/statements/{statement_id}", status_code=204)
def delete_statement(statement_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Remove an import. Entries already booked from it stay in the books."""
    db.delete(owned(db, BankStatement, statement_id, business, "Statement"))
    db.commit()
    return Response(status_code=204)


@router.get("/lines")
def list_lines(
    account_id: int,
    status: str | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    stmt = select(BankLine).where(BankLine.business_id == business.id, BankLine.account_id == account_id)
    if status:
        stmt = stmt.where(BankLine.status == status)
    lines = db.scalars(stmt.order_by(BankLine.date.desc(), BankLine.id.desc())).all()
    counts = dict(
        db.execute(
            select(BankLine.status, func.count())
            .where(BankLine.account_id == account_id, BankLine.business_id == business.id)
            .group_by(BankLine.status)
        ).all()
    )
    return {"lines": [_out(db, l) for l in lines], "counts": counts}


@router.get("/lines/{line_id}/candidates")
def line_candidates(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return reconcile.candidates(db, business, _line(db, business, line_id))


class MatchIn(BaseModel):
    type: str
    id: int


@router.post("/lines/{line_id}/match")
def match(line_id: int, data: MatchIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = _line(db, business, line_id)
    if line.status != "unmatched":
        raise HTTPException(409, "This line is already reconciled")
    if not any(c["type"] == data.type and c["id"] == data.id for c in reconcile.candidates(db, business, line)):
        raise HTTPException(
            400, "That entry doesn't match this line (account, amount or date differ, or it's already matched)"
        )
    line.status, line.match_type, line.match_id = "matched", data.type, data.id
    db.commit()
    return _out(db, line)


class BookItem(BaseModel):
    line_id: int
    kind: str
    party_id: int | None = None
    account_id: int | None = None
    account_name: str | None = None


class BookIn(BaseModel):
    items: list[BookItem]


@router.post("/book")
def book(data: BookIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Book several lines at once. Each line is saved on its own; failures come back with the reason."""
    items = {i.line_id: i for i in data.items}

    def book_one(line_id: int):
        item = items[line_id]
        reconcile.book(
            db, business, _line(db, business, line_id), item.kind, item.party_id, item.account_id, item.account_name
        )

    return run_bulk(db, list(items), book_one)


@router.post("/lines/{line_id}/undo")
def undo(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = _line(db, business, line_id)
    if line.status == "ignored":
        line.status = "unmatched"
    else:
        reconcile.undo(db, business, line)
    db.commit()
    return _out(db, line)


@router.post("/lines/{line_id}/ignore")
def ignore(line_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    line = _line(db, business, line_id)
    if line.status != "unmatched":
        raise HTTPException(409, "Only unreconciled lines can be ignored")
    line.status = "ignored"
    db.commit()
    return _out(db, line)


class BulkIn(BaseModel):
    action: str  # ignore | undo
    line_ids: list[int]


@router.post("/lines/bulk")
def bulk(data: BulkIn, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Ignore or undo many lines at once. Each line is saved on its own."""
    if data.action not in ("ignore", "undo"):
        raise HTTPException(400, "action must be ignore or undo")

    def act(line_id: int):
        line = _line(db, business, line_id)
        if data.action == "ignore":
            if line.status == "unmatched":
                line.status = "ignored"
        elif line.status == "ignored":
            line.status = "unmatched"
        elif line.status in ("matched", "booked"):
            reconcile.undo(db, business, line)

    return run_bulk(db, data.line_ids, act)


@router.post("/suggest")
def resuggest(account_id: int, business: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Run matching and suggestions again, e.g. after adding parties or an AI key."""
    lines = db.scalars(
        select(BankLine).where(
            BankLine.business_id == business.id, BankLine.account_id == account_id, BankLine.status == "unmatched"
        )
    ).all()
    matched = reconcile.auto_match(db, business, lines)
    counts = reconcile.suggest(db, business, [l for l in lines if l.status == "unmatched"])
    db.commit()
    return {"matched": matched, "suggested": counts}


@router.get("/reconciliation")
def reconciliation(
    account_id: int,
    as_of: date | None = None,
    business: Business = Depends(get_business),
    db: Session = Depends(get_db),
):
    _money_account(db, business, account_id)
    return reconcile.statement(db, business, account_id, as_of or date.today())
