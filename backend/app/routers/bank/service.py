"""Bank reconciliation: match statement lines to the books, suggest how to book the rest, and book them.

Suggestions come from four places, best first:
  1. history: how the user booked a similar narration before (this is how it "learns");
  2. party:   a party's name appears in the narration (UPI/NEFT lines usually carry it);
  3. rule:    common bank patterns: charges, interest, ATM and cash deposits;
  4. ai:      Gemini, for whatever is left.
"""

import re
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.db.models import Account, BankLine, Business, Expense, JournalEntry, JournalLine, Party, Payment
from app.db.scoping import owned
from app.routers.bank import repository
from app.routers.expenses.schemas import ExpenseIn
from app.routers.journals.schemas import JournalIn
from app.routers.payments.schemas import PaymentIn
from app.shared import ai
from app.shared.accounting import ensure_chart
from app.shared.gst import r2

MATCH_DAYS = 3
KINDS = ("receipt", "payment", "expense", "transfer", "journal")


# --- text helpers ---

_NOISE = re.compile(r"[^a-z ]+")
_STOP = {
    "upi",
    "neft",
    "imps",
    "rtgs",
    "ach",
    "nach",
    "to",
    "from",
    "by",
    "the",
    "ltd",
    "pvt",
    "private",
    "limited",
    "transfer",
    "trf",
    "payment",
    "txn",
    "ref",
    "inb",
    "mob",
    "cr",
    "dr",
    "a",
    "c",
    "ac",
    "and",
    "of",
    "for",
}


def tokens(text: str) -> set[str]:
    words = _NOISE.sub(" ", text.lower()).split()
    return {w for w in words if len(w) > 2 and w not in _STOP}


def _similar(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# --- matching to entries already in the books ---


def _taken(db: Session, business: Business) -> set[tuple[str, int]]:
    rows = db.execute(
        select(BankLine.match_type, BankLine.match_id).where(
            BankLine.business_id == business.id, BankLine.match_type.is_not(None)
        )
    )
    return {(t, i) for t, i in rows}


def candidates(db: Session, business: Business, line: BankLine, taken: set | None = None) -> list[dict]:
    """Book entries on the same account, for the same amount, within a few days, not already reconciled."""
    taken = _taken(db, business) if taken is None else taken
    lo, hi = line.date - timedelta(days=MATCH_DAYS), line.date + timedelta(days=MATCH_DAYS)
    amount = abs(line.amount)
    out = []
    direction = "in" if line.amount > 0 else "out"
    for p in db.scalars(
        select(Payment).where(
            Payment.business_id == business.id,
            Payment.account_id == line.account_id,
            Payment.direction == direction,
            func.abs(Payment.amount - amount) < 0.005,
            Payment.date.between(lo, hi),
        )
    ):
        out.append(
            {
                "type": "payment",
                "id": p.id,
                "date": p.date,
                "label": f"{'Receipt from' if direction == 'in' else 'Payment to'} {p.party_name}",
            }
        )
    if line.amount < 0:
        for e in db.scalars(
            select(Expense).where(
                Expense.business_id == business.id,
                Expense.account_id == line.account_id,
                func.abs(Expense.amount - amount) < 0.005,
                Expense.date.between(lo, hi),
            )
        ):
            out.append({"type": "expense", "id": e.id, "date": e.date, "label": f"Expense: {e.category}"})
    side = JournalLine.debit if line.amount > 0 else JournalLine.credit
    for jl in db.scalars(
        select(JournalLine)
        .join(JournalEntry)
        .where(
            JournalEntry.business_id == business.id,
            JournalLine.account_id == line.account_id,
            func.abs(side - amount) < 0.005,
            JournalEntry.date.between(lo, hi),
        )
    ):
        out.append(
            {
                "type": "journal",
                "id": jl.entry_id,
                "date": jl.entry.date,
                "label": f"{jl.entry.number}: {jl.entry.narration or 'Journal'}",
            }
        )
    out = [c for c in out if (c["type"], c["id"]) not in taken]
    out.sort(key=lambda c: abs((c["date"] - line.date).days))
    return out


def auto_match(db: Session, business: Business, lines: list[BankLine]) -> int:
    """Match lines that have exactly one candidate. Ambiguous ones are left for the user."""
    taken, matched = _taken(db, business), 0
    for line in lines:
        if line.status != "unmatched":
            continue
        found = candidates(db, business, line, taken)
        if len(found) == 1:
            line.status, line.match_type, line.match_id = "matched", found[0]["type"], found[0]["id"]
            taken.add((found[0]["type"], found[0]["id"]))
            matched += 1
    return matched


# --- suggestions ---

# (pattern, direction, kind, account system key or name, reason)
RULES = [
    (
        r"\b(int(erest)?\.? ?(pd|paid|cr|credit)|sb int|interest)\b",
        "in",
        "journal",
        "Interest Received",
        "Interest credited by the bank",
    ),
    (
        r"\b(chg|chgs|charges?|sms alert|annual fee|amc|min bal|gst on|service fee|commission)\b",
        "out",
        "expense",
        "Bank Charges",
        "Bank charge or fee",
    ),
    (r"\b(atm|cash wdl|cash withdrawal|self|atw|nwd)\b", "out", "transfer", "cash", "Cash withdrawn"),
    (r"\b(cash dep|cash deposit|by cash|cdm)\b", "in", "transfer", "cash", "Cash deposited"),
    (r"\b(salary|salaries|wages|payroll)\b", "out", "expense", "Salary", "Salary payment"),
    (r"\b(rent)\b", "out", "expense", "Rent", "Rent payment"),
    (
        r"\b(electricity|bescom|mseb|tneb|tata power|adani elec|bses|electric)\b",
        "out",
        "expense",
        "Electricity",
        "Electricity bill",
    ),
    (
        r"\b(airtel|jio|vodafone|vi |bsnl|broadband|internet)\b",
        "out",
        "expense",
        "Internet & phone",
        "Phone or internet bill",
    ),
    (r"\b(fuel|petrol|diesel|hpcl|iocl|bpcl|indian oil)\b", "out", "expense", "Fuel", "Fuel"),
]


def _history(db: Session, business: Business, line: BankLine, words: set[str]) -> dict | None:
    best, score = None, 0.0
    for prev in db.scalars(
        select(BankLine)
        .where(
            BankLine.business_id == business.id,
            BankLine.booked_as.is_not(None),
            BankLine.id != line.id,
        )
        .order_by(BankLine.id.desc())
        .limit(500)
    ):
        if (prev.amount > 0) != (line.amount > 0):
            continue
        s = _similar(words, tokens(prev.description))
        if s > score:
            best, score = prev, s
    if best is None or score < 0.5:
        return None
    return {
        **best.booked_as,
        "confidence": round(min(0.95, 0.6 + score / 2.5), 2),
        "source": "history",
        "reason": f"Booked the same way on {best.date:%d %b %Y}",
    }


def _name_in(name_words: set[str], words: set[str]) -> bool:
    """Every word of the name appears, in full or cut short (UPI writes "SHARMA TRAD" for "Sharma Traders")."""
    return bool(name_words) and all(any(w == t or (len(w) >= 4 and t.startswith(w)) for w in words) for t in name_words)


def _party(parties: list[Party], line: BankLine, words: set[str]) -> dict | None:
    digits = re.sub(r"\D", "", line.description)
    best = None
    for p in parties:
        name_words = tokens(p.name)
        phone = re.sub(r"\D", "", p.phone or "")[-10:]
        if _name_in(name_words, words) or (len(phone) == 10 and phone in digits):
            if best is None or len(name_words) > len(tokens(best.name)):  # prefer the most specific name
                best = p
    if best is None:
        return None
    return {
        "kind": "receipt" if line.amount > 0 else "payment",
        "party_id": best.id,
        "confidence": 0.85,
        "source": "party",
        "reason": f"Narration mentions {best.name}",
    }


def _rule(
    chart: dict[str, Account], expense_names: dict[str, Account], other_names: dict[str, Account], line: BankLine
) -> dict | None:
    text = line.description.lower()
    for pattern, direction, kind, target, reason in RULES:
        if (direction == "in") != (line.amount > 0) or not re.search(pattern, text):
            continue
        s = {"kind": kind, "confidence": 0.75, "source": "rule", "reason": reason}
        if kind == "transfer":
            if chart[target].id == line.account_id:
                continue
            s["account_id"] = chart[target].id
        else:
            names = expense_names if kind == "expense" else other_names
            acc = names.get(target.lower())
            s.update({"account_id": acc.id} if acc else {"account_name": target})
        return s
    return None


def suggest(db: Session, business: Business, lines: list[BankLine], use_ai: bool = True) -> dict:
    """Fill `suggestion` on unmatched lines. Returns counts by source."""
    chart = ensure_chart(db, business)
    parties = db.scalars(select(Party).where(Party.business_id == business.id)).all()
    accounts = db.scalars(select(Account).where(Account.business_id == business.id)).all()
    expense_names = {a.name.lower(): a for a in accounts if a.type == "expense" and a.system_key not in ("purchases",)}
    other_names = {
        a.name.lower(): a
        for a in accounts
        if a.type != "expense" and a.subtype not in ("cash", "bank", "receivable", "payable")
    }

    counts = {"history": 0, "party": 0, "rule": 0, "ai": 0}
    leftovers = []
    for line in lines:
        if line.status != "unmatched":
            continue
        words = tokens(line.description)
        s = (
            _history(db, business, line, words)
            or _party(parties, line, words)
            or _rule(chart, expense_names, other_names, line)
        )
        if s:
            line.suggestion = s
            counts[s["source"]] += 1
        else:
            line.suggestion = None
            leftovers.append(line)

    if use_ai and ai.available() and leftovers:
        money = [a for a in accounts if a.subtype in ("cash", "bank")]
        ids = {"party": {p.id for p in parties}, "account": {a.id for a in accounts}}
        by_id = {l.id: l for l in leftovers}
        for start in range(0, len(leftovers), 80):
            batch = leftovers[start : start + 80]
            try:
                guesses = ai.categorise(
                    business.name,
                    [
                        {"line_id": l.id, "date": l.date.isoformat(), "amount": l.amount, "narration": l.description}
                        for l in batch
                    ],
                    [{"id": p.id, "name": p.name, "type": p.party_type} for p in parties],
                    [
                        {"id": a.id, "name": a.name}
                        for a in accounts
                        if a.type == "expense" and a.system_key not in ("purchases", "purchase_returns", "round_off")
                    ],
                    [
                        {"id": a.id, "name": a.name, "type": a.type}
                        for a in accounts
                        if a.type != "expense"
                        and a.subtype not in ("cash", "bank", "receivable", "payable", "tax")
                        and a.system_key not in ("sales", "sales_returns", "obe")
                    ],
                    [{"id": a.id, "name": a.name} for a in money if a.id != batch[0].account_id],
                )
            except ai.AIError:
                break  # keep what the rules found; the user can retry
            for g in guesses:
                line = by_id.get(g.get("line_id"))
                if line is None or g.get("kind") not in KINDS:
                    continue
                s = {
                    "kind": g["kind"],
                    "confidence": round(float(g.get("confidence") or 0), 2),
                    "source": "ai",
                    "reason": (g.get("reason") or "")[:120],
                }
                if g.get("party_id") in ids["party"]:
                    s["party_id"] = g["party_id"]
                if g.get("account_id") in ids["account"]:
                    s["account_id"] = g["account_id"]
                elif g.get("new_account_name"):
                    s["account_name"] = g["new_account_name"][:80]
                line.suggestion = s
                counts["ai"] += 1
    return counts


# --- booking ---


def _named_account(db: Session, business: Business, account_id: int | None, name: str | None, type_: str) -> Account:
    if account_id:
        acc = db.get(Account, account_id)
        if acc is None or acc.business_id != business.id:
            raise NotFound("Account not found")
        return acc
    if not name:
        raise BadRequest("Pick an account")
    acc = db.scalar(
        select(Account).where(
            Account.business_id == business.id, Account.type == type_, func.lower(Account.name) == name.strip().lower()
        )
    )
    if acc is None:
        acc = Account(business_id=business.id, name=name.strip(), type=type_)
        db.add(acc)
        db.flush()
    return acc


def book(
    db: Session,
    business: Business,
    line: BankLine,
    kind: str,
    party_id: int | None = None,
    account_id: int | None = None,
    account_name: str | None = None,
) -> None:
    """Create the book entry for a statement line and link them, in one transaction (the caller commits).

    Uses the same services as the Payments/Expenses/Accounts screens, so their permission checks, period
    lock and audit log apply: a CA, who can only view payments and expenses, can book transfers and
    journals from the bank but not receipts, payments or expenses.
    """
    from app.routers.expenses import service as exp_svc
    from app.routers.journals import service as jv_svc
    from app.routers.payments import service as pay_svc

    db.refresh(line, with_for_update=True)  # a double submit can't book the same line twice
    if line.status != "unmatched":
        raise Conflict("This line is already reconciled")
    money = db.get(Account, line.account_id)
    mode = "cash" if money.subtype == "cash" else "bank"
    amount = abs(line.amount)
    note = line.description[:500]
    booked_as = {"kind": kind}

    if kind in ("receipt", "payment"):
        if (kind == "receipt") != (line.amount > 0):
            raise BadRequest("Money in is a receipt, money out is a payment")
        if not party_id:
            raise BadRequest("Pick the party")
        entry = pay_svc.create_payment(
            db,
            business,
            PaymentIn(
                direction="in" if kind == "receipt" else "out",
                party_id=party_id,
                date=line.date,
                amount=amount,
                mode=mode,
                account_id=money.id,
                reference=(line.reference or "")[:100] or None,
                notes=note,
            ),
        )
        line.match_type = "payment"
        booked_as["party_id"] = party_id
    elif kind == "expense":
        if line.amount > 0:
            raise BadRequest("Only money going out can be an expense")
        head = _named_account(db, business, account_id, account_name, "expense")
        if head.type != "expense":
            raise BadRequest(f"{head.name} is not an expense account")
        entry = exp_svc.create_expense(
            db,
            business,
            ExpenseIn(
                category=head.name,
                date=line.date,
                amount=amount,
                mode=mode,
                account_id=money.id,
                notes=note,
            ),
        )
        line.match_type = "expense"
        booked_as["account_id"] = head.id
    elif kind in ("transfer", "journal"):
        if kind == "transfer":
            other = _named_account(db, business, account_id, None, "asset")
            if other.subtype not in ("cash", "bank") or other.id == money.id:
                raise BadRequest("Pick the other cash or bank account")
        else:
            income = line.amount > 0
            other = _named_account(db, business, account_id, account_name, "income" if income else "expense")
            if other.subtype in ("cash", "bank", "receivable", "payable"):
                raise BadRequest(
                    f"Use a {'transfer' if other.subtype in ('cash', 'bank') else 'receipt or payment'} for {other.name}",
                )
        dr, cr = (money, other) if line.amount > 0 else (other, money)
        entry = jv_svc.create_journal(
            db,
            business,
            JournalIn(
                date=line.date,
                narration=note,
                lines=[{"account_id": dr.id, "debit": amount}, {"account_id": cr.id, "credit": amount}],
            ),
        )
        line.match_type = "journal"
        booked_as["account_id"] = other.id
    else:
        raise BadRequest(f"Unknown kind: {kind}")

    db.flush()
    line.match_id = entry.id
    line.status = "booked"
    line.booked_as = booked_as


def undo(db: Session, business: Business, line: BankLine) -> None:
    """Unlink a line. If the entry was created from this line, delete that entry too. The caller commits."""
    from app.routers.expenses import service as exp_svc
    from app.routers.journals import service as jv_svc
    from app.routers.payments import service as pay_svc

    db.refresh(line, with_for_update=True)
    if line.status == "booked" and line.match_id:
        delete = {
            "payment": pay_svc.delete_payment,
            "expense": exp_svc.delete_expense,
            "journal": jv_svc.delete_journal,
        }[line.match_type]
        delete(db, business, line.match_id)
    line.status, line.match_type, line.match_id, line.booked_as = "unmatched", None, None, None


# --- reconciliation statement ---


def statement(db: Session, business: Business, account_id: int, as_of: date) -> dict:
    """Bank reconciliation statement: why the bank's balance and the books' balance differ."""
    from app.shared.accounting import Books

    books_balance = Books(db, business).ledger(account_id, None, as_of)["closing"]
    last = db.scalar(
        select(BankLine)
        .where(
            BankLine.account_id == account_id,
            BankLine.date <= as_of,
            BankLine.balance.is_not(None),
        )
        .order_by(BankLine.date.desc(), BankLine.id.desc())
        .limit(1)
    )
    bank_balance = last.balance if last else None

    taken = _taken(db, business)
    in_books_only = []
    for p in db.scalars(select(Payment).where(Payment.account_id == account_id, Payment.date <= as_of)):
        if ("payment", p.id) not in taken:
            in_books_only.append(
                {
                    "type": "payment",
                    "id": p.id,
                    "date": p.date,
                    "label": f"{'Receipt from' if p.direction == 'in' else 'Payment to'} {p.party_name}",
                    "amount": p.amount if p.direction == "in" else -p.amount,
                }
            )
    for e in db.scalars(select(Expense).where(Expense.account_id == account_id, Expense.date <= as_of)):
        if ("expense", e.id) not in taken:
            in_books_only.append(
                {"type": "expense", "id": e.id, "date": e.date, "label": f"Expense: {e.category}", "amount": -e.amount}
            )
    for jl in db.scalars(
        select(JournalLine).join(JournalEntry).where(JournalLine.account_id == account_id, JournalEntry.date <= as_of)
    ):
        if ("journal", jl.entry_id) not in taken:
            in_books_only.append(
                {
                    "type": "journal",
                    "id": jl.entry_id,
                    "date": jl.entry.date,
                    "label": f"{jl.entry.number}: {jl.entry.narration or 'Journal'}",
                    "amount": jl.debit - jl.credit,
                }
            )
    in_books_only.sort(key=lambda r: r["date"])

    first_line = db.scalar(select(func.min(BankLine.date)).where(BankLine.account_id == account_id))
    # Entries from before the first imported statement can't be on it, so they aren't "outstanding".
    outstanding = [r for r in in_books_only if first_line and r["date"] >= first_line]
    in_bank_only = db.scalars(
        select(BankLine).where(
            BankLine.account_id == account_id, BankLine.date <= as_of, BankLine.status == "unmatched"
        )
    ).all()

    deposits_pending = r2(sum(r["amount"] for r in outstanding if r["amount"] > 0))
    payments_pending = r2(-sum(r["amount"] for r in outstanding if r["amount"] < 0))
    bank_only = r2(sum(l.amount for l in in_bank_only))
    adjusted = r2(books_balance - deposits_pending + payments_pending + bank_only)
    return {
        "as_of": as_of,
        "books_balance": books_balance,
        "bank_balance": bank_balance,
        "deposits_not_in_bank": deposits_pending,
        "payments_not_in_bank": payments_pending,
        "bank_entries_not_in_books": bank_only,
        "adjusted_books_balance": adjusted,
        "difference": None if bank_balance is None else r2(bank_balance - adjusted),
        "outstanding": outstanding,
        "unmatched_count": len(in_bank_only),
        "first_statement_date": first_line,
    }


# --- actions on one statement line (the router saves after each) ---


def get_line(db: Session, business: Business, line_id: int) -> BankLine:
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


def line_out(db: Session, line: BankLine) -> dict:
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


def list_lines(db: Session, business: Business, account_id: int, status: str | None) -> dict:
    lines = repository.lines(db, business.id, account_id, status)
    return {
        "lines": [line_out(db, line) for line in lines],
        "counts": repository.status_counts(db, business.id, account_id),
    }


def match_line(db: Session, business: Business, line_id: int, match_type: str, match_id: int) -> BankLine:
    """Link a line to an existing entry. Only one of its candidates is accepted."""
    line = get_line(db, business, line_id)
    if line.status != "unmatched":
        raise Conflict("This line is already reconciled")
    if not any(c["type"] == match_type and c["id"] == match_id for c in candidates(db, business, line)):
        raise BadRequest("That entry doesn't match this line (account, amount or date differ, or it's already matched)")
    line.status, line.match_type, line.match_id = "matched", match_type, match_id
    return line


def undo_line(db: Session, business: Business, line_id: int) -> BankLine:
    """Back to unreconciled: un-ignore, unlink a match, or remove what was booked from it."""
    line = get_line(db, business, line_id)
    if line.status == "ignored":
        line.status = "unmatched"
    elif line.status in ("matched", "booked"):
        undo(db, business, line)
    return line


def ignore_line(db: Session, business: Business, line_id: int, *, strict: bool = True) -> BankLine:
    """Mark a line as not needing an entry. `strict=False` (bulk) skips lines already reconciled."""
    line = get_line(db, business, line_id)
    if line.status == "unmatched":
        line.status = "ignored"
    elif strict:
        raise Conflict("Only unreconciled lines can be ignored")
    return line


def rematch(db: Session, business: Business, account_id: int) -> dict:
    """Run matching and suggestions again, e.g. after adding parties or an AI key."""
    lines = repository.unmatched(db, business.id, account_id)
    matched = auto_match(db, business, lines)
    counts = suggest(db, business, [line for line in lines if line.status == "unmatched"])
    return {"matched": matched, "suggested": counts}
