import io
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.shared import ai
from tests.test_api import client  # noqa: F401

HDFC_CSV = """HDFC BANK Ltd.,,,,,,
Statement of account,,,,,,
Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance
02/03/26,UPI-SHARMA TRAD-sharma@okicici-ICIC0001-6012,000061234567,02/03/26,,"5,000.00","1,55,000.00"
03/03/26,ATW-512345XXXXXX1234-S1ANBG12-BANGALORE,,03/03/26,"2,000.00",,"1,53,000.00"
05/03/26,SMS ALERT CHGS INCL GST 01-12-25 TO 28-02-26,,05/03/26,17.70,,"1,52,982.30"
06/03/26,NEFT DR-HDFC0000001-DELTA DISTRIBUTORS-NETBANK,N065260012345,06/03/26,"10,000.00",,"1,42,982.30"
08/03/26,INT.PD:50100123456789:01-12-2025 TO 28-02-2026,,08/03/26,,120.00,"1,43,102.30"
10/03/26,UPI-SWIGGY-swiggy@axisbank-UTIB0000-6099,000061299999,10/03/26,450.00,,"1,42,652.30"
,,,,,,
,Opening Balance,,,Dr Count,Cr Count,Closing Bal
"""


def _setup(client):
    acc = {a["system_key"]: a for a in client.get("/api/accounts").json()}
    bank = acc["bank"]
    client.put(f"/api/accounts/{bank['id']}", json={**bank, "opening_balance": 150000}).raise_for_status()
    sharma = client.post("/api/parties", json={"name": "Sharma Traders"}).json()
    delta = client.post("/api/parties", json={"name": "Delta Distributors", "party_type": "supplier"}).json()
    # Already in the books: the supplier payment, so the statement line should match it automatically.
    client.post(
        "/api/payments",
        json={
            "direction": "out",
            "party_id": delta["id"],
            "date": "2026-03-06",
            "amount": 10000,
            "mode": "bank",
            "account_id": bank["id"],
        },
    ).raise_for_status()
    return acc, bank, sharma, delta


def _upload(client, account_id, text=HDFC_CSV, name="hdfc.csv"):
    return client.post(
        "/api/bank/import",
        data={"account_id": str(account_id)},
        files={"file": (name, text.encode() if isinstance(text, str) else text, "text/csv")},
    )


def test_import_match_suggest_book_and_reconcile(client, monkeypatch):
    acc, bank, sharma, delta = _setup(client)
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(
        ai,
        "categorise",
        lambda business, lines, *a: [
            {
                "line_id": l["line_id"],
                "kind": "expense",
                "new_account_name": "Staff Welfare",
                "confidence": 0.62,
                "reason": "Food delivery",
            }
            for l in lines
        ],
    )

    r = _upload(client, bank["id"])
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["imported"] == 6 and res["matched"] == 1
    assert res["suggested"] == {"history": 0, "party": 1, "rule": 3, "ai": 1}

    lines = {
        l["description"][:12]: l
        for l in client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"]
    }
    assert (
        lines["NEFT DR-HDFC"]["status"] == "matched"
        and lines["NEFT DR-HDFC"]["match_label"] == "Payment to Delta Distributors"
    )
    s = {k: v["suggestion"] for k, v in lines.items()}
    assert s["UPI-SHARMA T"]["kind"] == "receipt" and s["UPI-SHARMA T"]["party_id"] == sharma["id"]
    assert s["ATW-512345XX"] == {**s["ATW-512345XX"], "kind": "transfer", "account_id": acc["cash"]["id"]}
    assert s["SMS ALERT CH"]["kind"] == "expense" and s["SMS ALERT CH"]["account_name"] == "Bank Charges"
    assert s["INT.PD:50100"]["kind"] == "journal" and s["INT.PD:50100"]["account_name"] == "Interest Received"
    assert s["UPI-SWIGGY-s"]["source"] == "ai"

    # Book every suggestion in one go, as the "book all" button does.
    items = [
        {"line_id": l["id"], **{k: l["suggestion"].get(k) for k in ("kind", "party_id", "account_id", "account_name")}}
        for l in lines.values()
        if l["status"] == "unmatched"
    ]
    booked = client.post("/api/bank/book", json={"items": items}).json()
    assert booked["done"] == 5, booked

    rec = client.get("/api/bank/reconciliation", params={"account_id": bank["id"], "as_of": "2026-03-31"}).json()
    assert rec["bank_balance"] == 142652.30 and rec["books_balance"] == 142652.30 and rec["difference"] == 0
    assert rec["unmatched_count"] == 0
    assert client.get(f"/api/parties/{sharma['id']}").json()["balance"] == -5000  # received on account
    pnl = client.get("/api/reports/pnl", params={"date_from": "2026-03-01", "date_to": "2026-03-31"}).json()
    assert {x["name"]: x["amount"] for x in pnl["other_income"]} == {"Interest Received": 120}
    assert {x["name"] for x in pnl["expenses"]} >= {"Bank Charges", "Staff Welfare"}
    assert client.get("/api/reports/balance-sheet", params={"as_of": "2026-03-31"}).json()["balanced"]

    # The same file again is refused; a new statement learns from what was booked.
    assert _upload(client, bank["id"]).status_code == 409
    monkeypatch.setattr(ai, "available", lambda: False)
    again = "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n12/03/26,UPI-SWIGGY-swiggy@axisbank-UTIB0000-7011,300.00,,142352.30\n"
    assert _upload(client, bank["id"], again, "next.csv").json()["suggested"]["history"] == 1
    new = client.get("/api/bank/lines", params={"account_id": bank["id"], "status": "unmatched"}).json()["lines"][0]
    assert new["suggestion"]["kind"] == "expense" and new["suggestion"]["source"] == "history"


def test_undo_manual_match_and_ignore(client):
    acc, bank, sharma, delta = _setup(client)
    _upload(client, bank["id"])
    lines = client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"]
    sms = next(l for l in lines if l["description"].startswith("SMS"))
    client.post(
        "/api/bank/book", json={"items": [{"line_id": sms["id"], "kind": "expense", "account_name": "Bank Charges"}]}
    )
    assert len(client.get("/api/expenses").json()) == 1
    assert client.post(f"/api/bank/lines/{sms['id']}/undo").json()["status"] == "unmatched"
    assert client.get("/api/expenses").json() == []  # the entry created from the line goes too

    # An existing entry recorded a day later can be matched by hand.
    swiggy = next(l for l in lines if "SWIGGY" in l["description"])
    client.post(
        "/api/expenses",
        json={
            "category": "Staff Welfare",
            "date": "2026-03-11",
            "amount": 450,
            "mode": "bank",
            "account_id": bank["id"],
        },
    )
    cands = client.get(f"/api/bank/lines/{swiggy['id']}/candidates").json()
    assert len(cands) == 1
    assert (
        client.post(
            f"/api/bank/lines/{swiggy['id']}/match", json={"type": cands[0]["type"], "id": cands[0]["id"]}
        ).json()["status"]
        == "matched"
    )

    atm = next(l for l in lines if l["description"].startswith("ATW"))
    assert client.post(f"/api/bank/lines/{atm['id']}/ignore").json()["status"] == "ignored"
    assert client.post(f"/api/bank/lines/{atm['id']}/undo").json()["status"] == "unmatched"

    bad = client.post(
        "/api/bank/book", json={"items": [{"line_id": atm["id"], "kind": "receipt", "party_id": sharma["id"]}]}
    ).json()
    assert not bad["results"][0]["ok"] and "Money in is a receipt" in bad["results"][0]["error"]


def test_excel_statement(client):
    from openpyxl import Workbook

    acc, bank, *_ = _setup(client)
    wb = Workbook()
    ws = wb.active
    ws.append(["Account Statement"])
    ws.append([])
    ws.append(["Txn Date", "Description", "Amount", "Cr/Dr", "Balance"])
    ws.append([datetime(2026, 3, 4), "CASH DEPOSIT BRANCH", 3000, "CR", 153000])
    ws.append([datetime(2026, 3, 5), "CHQ PAID 000123", 1200.5, "DR", 151799.5])
    buf = io.BytesIO()
    wb.save(buf)
    r = _upload(client, bank["id"], buf.getvalue(), "stmt.xlsx")
    assert r.status_code == 201, r.text
    amounts = sorted(
        l["amount"] for l in client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"]
    )
    assert amounts == [-1200.5, 3000]


def test_pdf_needs_ai_and_uses_it(client, monkeypatch):
    acc, bank, *_ = _setup(client)
    r = client.post(
        "/api/bank/import",
        data={"account_id": str(bank["id"])},
        files={"file": ("s.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert r.status_code == 400 and "GEMINI_API_KEY" in r.json()["detail"]

    monkeypatch.setattr(
        ai,
        "extract_statement",
        lambda content, mime: {
            "closing_balance": 150500,
            "transactions": [{"date": "2026-03-15", "description": "NEFT CR ACME", "credit": 500, "balance": 150500}],
        },
    )
    r = client.post(
        "/api/bank/import",
        data={"account_id": str(bank["id"]), "use_ai": "false"},
        files={"file": ("s.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert r.status_code == 201 and r.json()["read_with_ai"] and r.json()["imported"] == 1


def test_bank_permissions_and_lock(client):
    acc, bank, *_ = _setup(client)
    _upload(client, bank["id"])
    team = client.post(
        "/api/team", json={"name": "S", "email": "bank-staff@x.com", "role": "staff", "password": "secret123"}
    )
    staff = TestClient(app)
    staff.headers["Authorization"] = (
        "Bearer "
        + staff.post("/api/auth/login", json={"email": "bank-staff@x.com", "password": "secret123"}).json()[
            "access_token"
        ]
    )
    staff.headers["X-Business-Id"] = str(client.get("/api/business").json()["id"])
    assert (
        team.status_code == 201 and staff.get("/api/bank/lines", params={"account_id": bank["id"]}).status_code == 403
    )

    client.put("/api/business/lock", json={"lock_date": "2026-03-31"})
    line = client.get("/api/bank/lines", params={"account_id": bank["id"], "status": "unmatched"}).json()["lines"][0]
    res = client.post(
        "/api/bank/book", json={"items": [{"line_id": line["id"], "kind": "journal", "account_name": "Suspense"}]}
    ).json()
    assert not res["results"][0]["ok"] and "locked" in res["results"][0]["error"]


def test_balance_check_only_changes_amounts_with_evidence():
    from datetime import date as d

    from app.routers.bank.statements import Row, check_balances

    def rows():
        return [
            Row(d(2026, 4, 1), "UPI/DR/rent", 5000, balance=45381.58),  # sign flipped: always fixed
            Row(d(2026, 4, 2), "NARENDRA", 20080, balance=65389.58),  # the statement says 20,008
            Row(d(2026, 4, 3), "KOTA", 5644, balance=71033.54),
        ]  # amount right, balance off by paise

    printed = {45381.58, 5000.0, 20008.0, 65389.58, 5644.0}
    r = rows()
    notes = check_balances(r, 50381.58, printed)
    assert r[0].amount == -5000 and r[1].amount == 20008 and r[2].amount == 5644
    assert len(notes) == 1 and notes[0].startswith("Corrected") and "NARENDRA" in notes[0]

    # A scanned PDF gives no text to check against: nothing but the sign is changed, and rows are flagged.
    r = rows()
    notes = check_balances(r, 50381.58, None)
    assert [x.amount for x in r] == [-5000, 20080, 5644]
    assert [n.split(" ")[0] for n in notes] == ["Check", "Check"]


def test_printed_amounts_reads_indian_grouping():
    from app.routers.bank.statements import _MONEY

    found = {
        float(m.replace(",", ""))
        for m in _MONEY.findall("B/F 50,381.58 NEFT 1,72,255.84 fee 6.00 ref 509215809890 12.5")
    }
    assert found == {50381.58, 172255.84, 6.0}


def test_long_pdfs_are_split_into_chunks():
    from pypdf import PdfWriter

    from app.routers.bank.statements import PAGES_PER_CHUNK, _pdf_chunks

    w = PdfWriter()
    for _ in range(PAGES_PER_CHUNK * 2 + 1):
        w.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    w.write(buf)
    assert len(_pdf_chunks(buf.getvalue())) == 3


HEADER = ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]
DATA = [
    ["01/04/25", "UPI SETTLEMENT -DB", "000000000000000", "01/04/25", "", 19830.0, 8515372.31],
    ["01/04/25", "UPI-DELHIVERY LIMITED", "0000799591149218", "01/04/25", 5000.0, "", 8510372.31],
]


def _amounts(client, bank_id):
    return sorted(l["amount"] for l in client.get("/api/bank/lines", params={"account_id": bank_id}).json()["lines"])


def test_old_binary_xls_like_hdfc_exports(client):
    import xlwt

    acc, bank, *_ = _setup(client)
    book = xlwt.Workbook()
    sheet = book.add_sheet("Sheet 1")
    for r, row in enumerate(
        [
            ["HDFC BANK Ltd."],
            [],
            ["M/S. SOME CUSTOMER"],
            ["*" * 20],
            HEADER,
            ["*" * 8] * 7,
            *DATA,
            [],
            ["STATEMENT SUMMARY :-"],
            ["Opening Balance", "", "", "", "Debits", "Credits", "Closing Bal"],
            [8495542.31, "", "", "", 5000.0, 19830.0, 8510372.31],
        ]
    ):
        for c, value in enumerate(row):
            sheet.write(r, c, value)
    buf = io.BytesIO()
    book.save(buf)
    r = _upload(client, bank["id"], buf.getvalue(), "Acct Statement_6455.xls")
    assert r.status_code == 201, r.text
    assert r.json()["imported"] == 2 and not r.json()["read_with_ai"] and r.json()["warnings"] == []
    assert _amounts(client, bank["id"]) == [-5000, 19830]


def test_xls_that_is_really_html_or_xlsx(client):
    from openpyxl import Workbook

    acc, bank, *_ = _setup(client)
    html = (
        "<html><body><table>"
        + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in [HEADER, *DATA])
        + "</table></body></html>"
    )
    assert _upload(client, bank["id"], html, "statement.xls").json()["imported"] == 2

    wb = Workbook()
    for row in [HEADER, ["05/04/25", "NEFT CR-ACME", "N1", "05/04/25", "", 1000, 8511372.31]]:
        wb.active.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    assert _upload(client, bank["id"], buf.getvalue(), "renamed.xls").json()["imported"] == 1
    assert _amounts(client, bank["id"]) == [-5000, 1000, 19830]


def test_bulk_book_ignore_and_undo(client):
    acc, bank, sharma, delta = _setup(client)
    csv_text = "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n" + "\n".join(
        f"0{d}/03/26,UPI-DELHIVERY LIMITED-delhivery@ybl-{d},{100 * d},,{150000 - 50 * d * (d + 1)}"
        for d in range(1, 6)
    )
    _upload(client, bank["id"], csv_text, "courier.csv")
    ids = [l["id"] for l in client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"]]
    # One choice for all five lines: book them as the same new expense head.
    res = client.post(
        "/api/bank/book",
        json={"items": [{"line_id": i, "kind": "expense", "account_name": "Courier Charges"} for i in ids]},
    ).json()
    assert res["done"] == 5
    assert sum(e["amount"] for e in client.get("/api/expenses").json() if e["category"] == "Courier Charges") == 1500
    assert sum(a["name"] == "Courier Charges" for a in client.get("/api/accounts").json()) == 1  # created once

    undone = client.post("/api/bank/lines/bulk", json={"action": "undo", "line_ids": ids}).json()
    assert undone["done"] == 5 and not [
        e for e in client.get("/api/expenses").json() if e["category"] == "Courier Charges"
    ]
    assert client.post("/api/bank/lines/bulk", json={"action": "ignore", "line_ids": ids[:3]}).json()["done"] == 3
    counts = client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["counts"]
    assert counts == {"ignored": 3, "unmatched": 2}
    assert client.post("/api/bank/lines/bulk", json={"action": "delete", "line_ids": ids}).status_code == 400
