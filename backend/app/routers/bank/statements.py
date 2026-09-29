"""Turn a bank statement file into rows.

CSV and Excel exports are read directly: the header row is found by its column names, which differ from bank
to bank ("Narration", "Particulars", "Withdrawal Amt.", "Debit", "Dr"...). PDFs, and spreadsheets whose
layout isn't recognised, go to Gemini.
"""

import csv
import hashlib
import io
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser

from app.shared import ai
from app.shared.gst import r2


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
    "%d/%m/%Y",
    "%d/%m/%y",
    "%d-%m-%Y",
    "%d-%m-%y",
    "%d.%m.%Y",
    "%d.%m.%y",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %y",
    "%d/%b/%Y",
    "%d/%b/%y",
    "%d %B %Y",
    "%d-%B-%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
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
    "description": [
        "narration",
        "description",
        "particulars",
        "transaction details",
        "remarks",
        "details",
        "transaction remarks",
        "transaction description",
    ],
    "reference": [
        "chq./ref.no.",
        "chq/ref no",
        "ref no./cheque no.",
        "cheque no",
        "chq no",
        "ref no",
        "reference",
        "utr",
        "cheque number",
        "chq./ref. no.",
    ],
    "debit": [
        "withdrawal amt.",
        "withdrawal amount",
        "withdrawal",
        "withdrawals",
        "debit amount",
        "debit",
        "dr amount",
        "dr",
    ],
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
        for raw in rows[i + 1 :]:

            def cell(k: str, raw=raw, cols=cols):  # bound now: only used within this row
                return raw[cols[k]] if k in cols and cols[k] < len(raw) else None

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
            return Parsed(out, source, closing, warnings=check_balances(out, None))
    return None


PAGES_PER_CHUNK = 8  # a few pages per AI call: a year's statement in one call overflows the model's answer
MAX_PAGES = 200


def _pdf_chunks(content: bytes) -> list[bytes]:
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ImportError_(
                "This PDF is password-protected. Open it with the password, save or print a copy "
                "without one, and upload that (or download the Excel/CSV statement instead)."
            )
        pages = len(reader.pages)
    except PdfReadError:
        return [content]  # can't split it; let the AI try the file whole
    if pages > MAX_PAGES:
        raise ImportError_(
            f"This statement has {pages} pages. Upload up to {MAX_PAGES} pages at a time (e.g. a quarter)."
        )
    if pages <= PAGES_PER_CHUNK:
        return [content]
    chunks = []
    for start in range(0, pages, PAGES_PER_CHUNK):
        writer = PdfWriter()
        for page in reader.pages[start : start + PAGES_PER_CHUNK]:
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        chunks.append(buf.getvalue())
    return chunks


_MONEY = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{2,3})*\.\d{2}(?!\d)|(?<![\d.,])\d+\.\d{2}(?!\d)")


def printed_amounts(content: bytes) -> set[float] | None:
    """Every money figure in a PDF's text layer, or None for scanned PDFs (no text to check against)."""
    from pypdf import PdfReader

    try:
        text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(content)).pages)
    except Exception:
        return None
    found = {round(float(m.replace(",", "")), 2) for m in _MONEY.findall(text)}
    return found or None


def check_balances(rows: list[Row], opening: float | None, printed: set[float] | None = None) -> list[str]:
    """Walk the printed running balance and catch misread figures. Returns notes for the user.

    An amount is only changed when there's evidence: a flipped sign (same figure, wrong direction), or the
    PDF's own text contains the balance-change figure but not the amount that was read. Otherwise the row is
    left as read and flagged. A wrong amount in the books is worse than a row to double-check.
    """
    notes, prev = [], opening
    for row in rows:
        if prev is not None and row.balance is not None and abs(prev + row.amount - row.balance) > 0.01:
            label = f'{row.date:%d %b %Y} "{row.description[:40]}"'
            change = round(row.balance - prev, 2)
            if abs(change + row.amount) <= 0.01:
                row.amount = change  # right figure, wrong direction
            elif printed is not None and abs(row.amount) in printed and abs(change) not in printed:
                pass  # the amount is printed as read; a balance was misread, the books are unaffected
            elif printed is not None and abs(change) in printed and abs(row.amount) not in printed:
                notes.append(
                    f"Corrected {label}: read as {abs(row.amount):,.2f}, the statement shows {abs(change):,.2f}."
                )
                row.amount = change
            else:
                notes.append(f"Check {label}: amount {row.amount:,.2f}, but the balance changed by {change:,.2f}.")
        if row.balance is not None:
            prev = row.balance
        elif prev is not None:
            prev = round(prev + row.amount, 2)
    return notes


def _from_ai(content: bytes, mime: str, source: str) -> Parsed:
    if not ai.available():
        ai.extract_statement(content, mime)  # raises the "add GEMINI_API_KEY" message
    if mime == "application/pdf":
        chunks = _pdf_chunks(content)
        with ThreadPoolExecutor(max_workers=2) as pool:  # gentler on rate limits than one call per chunk at once
            parts = list(pool.map(lambda c: ai.extract_statement(c, mime), chunks))
        data = {
            "opening_balance": parts[0].get("opening_balance"),
            "closing_balance": parts[-1].get("closing_balance"),
            "transactions": [t for p in parts for t in p.get("transactions", [])],
        }
    else:
        data = ai.extract_statement(content, mime)
    rows = []
    for t in data.get("transactions", []):
        d = parse_date(t.get("date"))
        amount = (t.get("credit") or 0) - abs(t.get("debit") or 0)
        if d is None or abs(amount) < 0.005:
            continue
        rows.append(
            Row(
                d,
                (t.get("description") or "(no narration)").strip(),
                r2(amount),
                (t.get("reference") or None),
                t.get("balance"),
            )
        )
    if not rows:
        raise ImportError_("No transactions were found in this file.")
    printed = printed_amounts(content) if mime == "application/pdf" else None
    warnings = check_balances(rows, data.get("opening_balance"), printed)
    return Parsed(rows, source, data.get("closing_balance") or rows[-1].balance, used_ai=True, warnings=warnings)


def _csv(content: bytes) -> Parsed:
    text = content.decode("utf-8-sig", "replace")
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    parsed = _table(_capped(csv.reader(io.StringIO(text), dialect)), "csv")
    return parsed or _from_ai(content, "text/csv", "csv")


class _HtmlTable(HTMLParser):
    """Rows of every <table> in an HTML page. Some banks save statements as HTML with an .xls name."""

    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


MAX_ROWS = 50_000  # a year of a busy current account is a few thousand; guards against decompression bombs


def _capped(rows):
    out = []
    for row in rows:
        out.append(row)
        if len(out) > MAX_ROWS:
            raise ImportError_(f"This file has more than {MAX_ROWS:,} rows. Split it into shorter periods.")
    return out


def spreadsheet_rows(content: bytes) -> list[list]:
    """Cells of an Excel export, decided by what the file really is rather than its extension."""
    if content.startswith(b"\xd0\xcf\x11\xe0"):  # old binary .xls (what HDFC and others export)
        import xlrd

        try:
            book = xlrd.open_workbook(file_contents=content)
        except xlrd.XLRDError as e:
            raise ImportError_("This .xls file couldn't be read. Open it in Excel and save as .xlsx or .csv.") from e
        if sum(sheet.nrows for sheet in book.sheets()) > MAX_ROWS:
            raise ImportError_(f"This file has more than {MAX_ROWS:,} rows. Split it into shorter periods.")
        rows = []
        for sheet in book.sheets():
            for r in range(sheet.nrows):
                row = []
                for cell in sheet.row(r):
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        row.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                    else:
                        row.append(cell.value)
                rows.append(row)
        return rows
    if content.startswith(b"PK"):  # .xlsx, sometimes saved with an .xls name
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        return _capped(list(r) for ws in wb.worksheets for r in ws.iter_rows(values_only=True))
    text = content.decode("utf-8-sig", "replace")
    if "<table" in text.lower():
        parser = _HtmlTable()
        parser.feed(text)
        return _capped(parser.rows)
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _capped(csv.reader(io.StringIO(text), dialect))


def parse(filename: str, content: bytes) -> Parsed:
    name = filename.lower()
    try:
        if name.endswith(".pdf"):
            return _from_ai(content, "application/pdf", "pdf")
        if name.endswith((".xlsx", ".xlsm", ".xls")):
            rows = spreadsheet_rows(content)
            parsed = _table(rows, "xlsx")
            text = "\n".join(",".join("" if c is None else str(c) for c in r) for r in rows)
            return parsed or _from_ai(text.encode(), "text/csv", "xlsx")
        if name.endswith((".csv", ".txt")):
            return _csv(content)
        raise ImportError_("Upload a CSV, Excel (.xls or .xlsx) or PDF statement.")
    except ai.AIError as e:
        raise ImportError_(str(e)) from e


def fingerprint(account_id: int, row: Row, occurrence: int) -> str:
    """Same account, date, amount and narration (and position among identical rows) = same transaction."""
    key = f"{account_id}|{row.date}|{row.amount:.2f}|{_norm(row.description)}|{row.balance}|{occurrence}"
    return hashlib.sha256(key.encode()).hexdigest()
