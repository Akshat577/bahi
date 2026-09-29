"""Importing a bank statement file: read it, skip rows seen before, store the rest, then match and suggest."""

from collections import Counter

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict
from app.core.ratelimit import STATEMENT_IMPORT
from app.db.models import Account, BankLine, BankStatement, Business
from app.db.scoping import owned
from app.routers.bank import repository
from app.routers.bank import service as reconcile
from app.routers.bank.statements import ImportError_, fingerprint, parse
from app.shared import ai

MAX_UPLOAD = 15 * 1024 * 1024


def money_account(db: Session, business: Business, account_id: int) -> Account:
    account = owned(db, Account, account_id, business, "Account")
    if account.subtype not in ("cash", "bank"):
        raise BadRequest(f"{account.name} is not a cash or bank account")
    return account


def import_statement(
    db: Session, business: Business, account_id: int, filename: str | None, content: bytes, use_ai: bool
) -> dict:
    account = money_account(db, business, account_id)
    STATEMENT_IMPORT.hit(f"business:{business.id}")
    try:
        parsed = parse(filename or "statement.csv", content)
    except ImportError_ as e:
        raise BadRequest(str(e)) from e

    existing = repository.fingerprints(db, account.id)
    seen: Counter = Counter()
    statement = BankStatement(
        business_id=business.id,
        account_id=account.id,
        filename=(filename or "statement")[:255],
        source=parsed.source,
        period_from=min(r.date for r in parsed.rows),
        period_to=max(r.date for r in parsed.rows),
        closing_balance=parsed.closing_balance,
        uploaded_by=business.actor.name,
    )
    new_lines, duplicates = [], 0
    for row in parsed.rows:
        # Two identical rows on one day are both real; the occurrence count keeps their fingerprints apart.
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
        raise Conflict(f"All {duplicates} rows in this file were already imported")
    statement.lines = new_lines
    db.add(statement)
    db.flush()
    matched = reconcile.auto_match(db, business, new_lines)
    counts = reconcile.suggest(db, business, new_lines, use_ai=use_ai)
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


def list_statements(db: Session, business: Business, account_id: int | None) -> list[dict]:
    out = []
    for s in repository.statements(db, business.id, account_id):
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
                "counts": dict(Counter(line.status for line in s.lines)),
            }
        )
    return out


def delete_statement(db: Session, business: Business, statement_id: int) -> None:
    """Remove an import. Entries already booked from it stay in the books."""
    db.delete(owned(db, BankStatement, statement_id, business, "Statement"))
