import io
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.services import ai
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
    client.post("/api/payments", json={"direction": "out", "party_id": delta["id"], "date": "2026-03-06",
                                       "amount": 10000, "mode": "bank", "account_id": bank["id"]}).raise_for_status()
    return acc, bank, sharma, delta


def _upload(client, account_id, text=HDFC_CSV, name="hdfc.csv"):
    return client.post("/api/bank/import", data={"account_id": str(account_id)},
                       files={"file": (name, text.encode() if isinstance(text, str) else text, "text/csv")})


def test_import_match_suggest_book_and_reconcile(client, monkeypatch):
    acc, bank, sharma, delta = _setup(client)
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "categorise", lambda business, lines, *a: [
        {"line_id": l["line_id"], "kind": "expense", "new_account_name": "Staff Welfare", "confidence": 0.62,
         "reason": "Food delivery"} for l in lines])

    r = _upload(client, bank["id"])
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["imported"] == 6 and res["matched"] == 1
    assert res["suggested"] == {"history": 0, "party": 1, "rule": 3, "ai": 1}

    lines = {l["description"][:12]: l for l in client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"]}
    assert lines["NEFT DR-HDFC"]["status"] == "matched" and lines["NEFT DR-HDFC"]["match_label"] == "Payment to Delta Distributors"
    s = {k: v["suggestion"] for k, v in lines.items()}
    assert s["UPI-SHARMA T"]["kind"] == "receipt" and s["UPI-SHARMA T"]["party_id"] == sharma["id"]
    assert s["ATW-512345XX"] == {**s["ATW-512345XX"], "kind": "transfer", "account_id": acc["cash"]["id"]}
    assert s["SMS ALERT CH"]["kind"] == "expense" and s["SMS ALERT CH"]["account_name"] == "Bank Charges"
    assert s["INT.PD:50100"]["kind"] == "journal" and s["INT.PD:50100"]["account_name"] == "Interest Received"
    assert s["UPI-SWIGGY-s"]["source"] == "ai"

    # Book every suggestion in one go, as the "book all" button does.
    items = [{"line_id": l["id"], **{k: l["suggestion"].get(k) for k in ("kind", "party_id", "account_id", "account_name")}}
             for l in lines.values() if l["status"] == "unmatched"]
    booked = client.post("/api/bank/book", json={"items": items}).json()
    assert booked["booked"] == 5, booked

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
    client.post("/api/bank/book", json={"items": [{"line_id": sms["id"], "kind": "expense", "account_name": "Bank Charges"}]})
    assert len(client.get("/api/expenses").json()) == 1
    assert client.post(f"/api/bank/lines/{sms['id']}/undo").json()["status"] == "unmatched"
    assert client.get("/api/expenses").json() == []  # the entry created from the line goes too

    # An existing entry recorded a day later can be matched by hand.
    swiggy = next(l for l in lines if "SWIGGY" in l["description"])
    client.post("/api/expenses", json={"category": "Staff Welfare", "date": "2026-03-11", "amount": 450,
                                       "mode": "bank", "account_id": bank["id"]})
    cands = client.get(f"/api/bank/lines/{swiggy['id']}/candidates").json()
    assert len(cands) == 1
    assert client.post(f"/api/bank/lines/{swiggy['id']}/match", json={"type": cands[0]["type"], "id": cands[0]["id"]}).json()["status"] == "matched"

    atm = next(l for l in lines if l["description"].startswith("ATW"))
    assert client.post(f"/api/bank/lines/{atm['id']}/ignore").json()["status"] == "ignored"
    assert client.post(f"/api/bank/lines/{atm['id']}/undo").json()["status"] == "unmatched"

    bad = client.post("/api/bank/book", json={"items": [{"line_id": atm["id"], "kind": "receipt", "party_id": sharma["id"]}]}).json()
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
    amounts = sorted(l["amount"] for l in client.get("/api/bank/lines", params={"account_id": bank["id"]}).json()["lines"])
    assert amounts == [-1200.5, 3000]


def test_pdf_needs_ai_and_uses_it(client, monkeypatch):
    acc, bank, *_ = _setup(client)
    r = client.post("/api/bank/import", data={"account_id": str(bank["id"])}, files={"file": ("s.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 400 and "GEMINI_API_KEY" in r.json()["detail"]

    monkeypatch.setattr(ai, "extract_statement", lambda content, mime: {"closing_balance": 150500, "transactions": [
        {"date": "2026-03-15", "description": "NEFT CR ACME", "credit": 500, "balance": 150500}]})
    r = client.post("/api/bank/import", data={"account_id": str(bank["id"]), "use_ai": "false"},
                    files={"file": ("s.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 201 and r.json()["read_with_ai"] and r.json()["imported"] == 1


def test_bank_permissions_and_lock(client):
    acc, bank, *_ = _setup(client)
    _upload(client, bank["id"])
    team = client.post("/api/team", json={"name": "S", "email": "bank-staff@x.com", "role": "staff", "password": "secret1"})
    staff = TestClient(app)
    staff.headers["Authorization"] = "Bearer " + staff.post("/api/auth/login", json={"email": "bank-staff@x.com", "password": "secret1"}).json()["access_token"]
    staff.headers["X-Business-Id"] = str(client.get("/api/business").json()["id"])
    assert team.status_code == 201 and staff.get("/api/bank/lines", params={"account_id": bank["id"]}).status_code == 403

    client.put("/api/business/lock", json={"lock_date": "2026-03-31"})
    line = client.get("/api/bank/lines", params={"account_id": bank["id"], "status": "unmatched"}).json()["lines"][0]
    res = client.post("/api/bank/book", json={"items": [{"line_id": line["id"], "kind": "journal", "account_name": "Suspense"}]}).json()
    assert not res["results"][0]["ok"] and "locked" in res["results"][0]["error"]
