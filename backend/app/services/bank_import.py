"""Turn a bank statement file into rows.

CSV and Excel exports are read directly: the header row is found by its column names, which differ from bank
to bank ("Narration", "Particulars", "Withdrawal Amt.", "Debit", "Dr"...). PDFs, and spreadsheets whose
layout isn't recognised, go to Gemini.
"""

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from . import ai
from .gst import r2


@dataclass
class Row:
    date: date
    description: str
    amount: float  # + in, − out
    reference: str | None = None
    balance: float | None = None


@dataclass
class Parsed:
    rows: list[Row]
    source: str  # csv | xlsx | pdf
    closing_balance: float | None = None
    used_ai: bool = False
    warnings: list[str] = field(default_factory=list)


class ImportError_(ValueError):
    """Shown to the user as-is."""


# --- cell parsing ---

_DATE_FORMATS = [
    "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d.%m.%Y", "%d.%m.%y",
    "%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %y", "%d/%b/%Y", "%d/%b/%y", "%d %B %Y", "%d-%B-%Y",
    "%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S",
]


def parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:  # day-first: Indian statements never put the month first
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(value) -> float | None:
    """'1,23,456.78', '₹ 500', '(200.00)', '1,000 Cr', '250.00 Dr' → float. Blank → None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
    if not text or text in {"-", "--"}:
        return None
    sign = 1
    if text.startswith("(") and text.endswith(")"):
        sign, text = -1, text[1:-1]
    m = re.fullmatch(r"(-?[\d.]+)\s*(cr|dr)?\.?", text, re.I)
    if not m:
        return None
    try:
        number = float(m.group(1))
    except ValueError:
        return None
    if m.group(2) and m.group(2).lower() == "dr":
        sign = -sign
    return sign * number


# --- column detection ---

_HEADERS = {
    "date": ["txn date", "transaction date", "tran date", "value date", "date", "posting date", "value dt", "txn dt"],
    "description": ["narration", "description", "particulars", "transaction details", "remarks", "details",
                    "transaction remarks", "transaction description"],
    "reference": ["chq./ref.no.", "chq/ref no", "ref no./cheque no.", "cheque no", "chq no", "ref no",
                  "reference", "utr", "cheque number", "chq./ref. no."],
    "debit": ["withdrawal amt.", "withdrawal amount", "withdrawal", "withdrawals", "debit amount", "debit", "dr amount", "dr"],
    "credit": ["deposit amt.", "deposit amount", "deposit", "deposits", "credit amount", "credit", "cr amount", "cr"],
    "amount": ["amount", "transaction amount", "amount (inr)", "txn amount"],
    "drcr": ["cr/dr", "dr/cr", "type", "debit/credit", "transaction type"],
    "balance": ["closing balance", "balance", "balance amt.", "running balance", "available balance", "balance (inr)"],
}


def _norm(cell) -> str:
    return re.sub(r"\s+", " ", str(cell or "").strip().lower())


def _detect(header: list) -> dict[str, int] | None:
    cols = [_norm(c) for c in header]
    found: dict[str, int] = {}
    for key, names in _HEADERS.items():
        for name in names:  # names are in priority order, e.g. "txn date" before "value date"
            if name in cols and cols.index(name) not in found.values():
                found[key] = cols.index(name)
                break
    has_money = ("debit" in found and "credit" in found) or "amount" in found
    return found if "date" in found and "description" in found and has_money else None


def _table(rows: list[list], source: str) -> Parsed | None:
    for i, header in enumerate(rows[:40]):
        cols = _detect(header)
        if cols is None:
            continue
        out, closing = [], None
        for raw in rows[i + 1:]:
            cell = lambda k: raw[cols[k]] if k in cols and cols[k] < len(raw) else None  # noqa: E731
            d = parse_date(cell("date"))
            if d is None:
                continue  # blank, separator, "Opening balance" or totals row
            if "debit" in cols and "credit" in cols:
                amount = (parse_amount(cell("credit")) or 0) - abs(parse_amount(cell("debit")) or 0)
            else:
                amount = parse_amount(cell("amount")) or 0
                flag = _norm(cell("drcr"))
                if flag.startswith("d") or flag == "withdrawal":
                    amount = -abs(amount)
                elif flag.startswith("c") or flag == "deposit":
                    amount = abs(amount)
            if abs(amount) < 0.005:
                continue
            balance = parse_amount(cell("balance"))
            ref = str(cell("reference") or "").strip() or None
            desc = re.sub(r"\s+", " ", str(cell("description") or "")).strip() or "(no narration)"
            out.append(Row(d, desc, r2(amount), ref if ref not in {"0", "-"} else None, balance))
            if balance is not None:
                closing = balance
        if out:
            return Parsed(out, source, closing)
    return None


def _from_ai(content: bytes, mime: str, source: str) -> Parsed:
    data = ai.extract_statement(content, mime)
    rows = []
    for t in data.get("transactions", []):
        d = parse_date(t.get("date"))
        amount = (t.get("credit") or 0) - abs(t.get("debit") or 0)
        if d is None or abs(amount) < 0.005:
            continue
        rows.append(Row(d, (t.get("description") or "(no narration)").strip(), r2(amount),
                        (t.get("reference") or None), t.get("balance")))
    if not rows:
        raise ImportError_("No transactions were found in this file.")
    return Parsed(rows, source, data.get("closing_balance") or (rows[-1].balance if rows else None), used_ai=True)


def parse(filename: str, content: bytes) -> Parsed:
    name = filename.lower()
    try:
        if name.endswith(".pdf"):
            return _from_ai(content, "application/pdf", "pdf")
        if name.endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            rows = [list(r) for ws in wb.worksheets for r in ws.iter_rows(values_only=True)]
            parsed = _table(rows, "xlsx")
            text = "\n".join(",".join("" if c is None else str(c) for c in r) for r in rows)
            return parsed or _from_ai(text.encode(), "text/csv", "xlsx")
        if name.endswith((".csv", ".txt")):
            text = content.decode("utf-8-sig", "replace")
            try:
                dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            parsed = _table(list(csv.reader(io.StringIO(text), dialect)), "csv")
            return parsed or _from_ai(content, "text/csv", "csv")
        if name.endswith(".xls"):
            raise ImportError_("Old .xls files aren't supported. Open it in Excel and save as .xlsx or .csv.")
        raise ImportError_("Upload a CSV, Excel (.xlsx) or PDF statement.")
    except ai.AIError as e:
        raise ImportError_(str(e)) from e


def fingerprint(account_id: int, row: Row, occurrence: int) -> str:
    """Same account, date, amount and narration (and position among identical rows) = same transaction."""
    key = f"{account_id}|{row.date}|{row.amount:.2f}|{_norm(row.description)}|{row.balance}|{occurrence}"
    return hashlib.sha256(key.encode()).hexdigest()
