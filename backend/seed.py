"""Create a demo business with sample data.

Logins (password demo1234): demo@bahi.app (owner), staff@bahi.app (billing staff), ca@bahi.app (CA).
Run from the backend folder: python seed.py  (use --reset to wipe the demo accounts first)
"""

import json
import os
import sys
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db.models import User
from app.db.session import SessionLocal
from app.main import app

EMAIL, PASSWORD = "demo@bahi.app", "demo1234"
TEAM = [("Priya Nair", "staff@bahi.app", "staff"), ("CA Anil Mehta", "ca@bahi.app", "ca")]


def gstin(first14: str) -> str:
    """Add the check digit, so demo GSTINs pass validation."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = sum((lambda p: p // 36 + p % 36)(chars.index(ch) * (2 if i % 2 else 1)) for i, ch in enumerate(first14))
    return first14 + chars[(36 - total % 36) % 36]


def main() -> None:
    default = "false" if os.getenv("APP_ENV") == "production" else "true"
    if os.getenv("SEED_DEMO", default).lower() in ("0", "false", "no"):
        print("SEED_DEMO is off: not creating the demo business.")
        return
    db = SessionLocal()
    existing = db.query(User).filter_by(email=EMAIL).first()
    if existing and "--reset" not in sys.argv:
        print(f"Demo account already exists ({EMAIL}). Pass --reset to recreate it.")
        return
    if existing:
        db.delete(existing)
    for _, email, _ in TEAM:
        member = db.query(User).filter_by(email=email).first()
        if member:
            db.delete(member)
    db.commit()
    db.close()

    c = TestClient(app)
    token = c.post(
        "/api/auth/register",
        json={"name": "Ravi Kumar", "email": EMAIL, "password": PASSWORD, "business_name": "Kumar Electronics"},
    ).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {token}"

    def post(path, body):
        r = c.post(path, json=body)
        r.raise_for_status()
        return r.json()

    business_gstin = gstin("29ABCDE1234F1Z")
    c.put(
        "/api/business",
        json={
            "name": "Kumar Electronics",
            "gstin": business_gstin,
            "phone": "9876543210",
            "email": EMAIL,
            "address": "12, MG Road, Bengaluru 560001",
            "state": "29-Karnataka",
            "bank_details": "HDFC Bank · A/c 50100123456789 · IFSC HDFC0001234",
            "terms": "Goods once sold will not be taken back. Payment due within 15 days.",
            "sale_prefix": "INV-",
            "estimate_prefix": "EST-",
            "purchase_prefix": "PUR-",
        },
    ).raise_for_status()

    # Cash and bank: opening balances, and a second bank account.
    accounts = {a["system_key"] or a["name"]: a for a in c.get("/api/accounts").json()}
    c.put(
        f"/api/accounts/{accounts['cash']['id']}", json={**accounts["cash"], "opening_balance": 25000}
    ).raise_for_status()
    c.put(
        f"/api/accounts/{accounts['bank']['id']}",
        json={
            **accounts["bank"],
            "name": "HDFC Current A/c",
            "opening_balance": 150000,
            "details": "A/c 50100123456789 · IFSC HDFC0001234",
        },
    ).raise_for_status()
    sbi = post(
        "/api/accounts",
        {
            "name": "SBI Savings A/c",
            "type": "asset",
            "subtype": "bank",
            "details": "A/c 30211223344 · IFSC SBIN0000813",
        },
    )

    customers = [
        post(
            "/api/parties",
            {
                "name": "Sharma Traders",
                "phone": "9811111111",
                "gstin": gstin("29AAACS1111A1Z"),
                "state": "29-Karnataka",
                "address": "Jayanagar, Bengaluru",
            },
        ),
        post(
            "/api/parties",
            {
                "name": "Patel Stores",
                "phone": "9822222222",
                "state": "27-Maharashtra",
                "gstin": gstin("27AAACP2222B1Z"),
                "address": "Andheri, Mumbai",
            },
        ),
        post("/api/parties", {"name": "Anita Rao", "phone": "9833333333", "state": "29-Karnataka"}),
    ]
    supplier = post(
        "/api/parties",
        {
            "name": "Delta Distributors",
            "party_type": "supplier",
            "phone": "9844444444",
            "gstin": gstin("29AAACD4444C1Z"),
            "state": "29-Karnataka",
            "opening_balance": -15000,
        },
    )

    items = [
        post(
            "/api/items",
            {
                "name": "LED Bulb 9W",
                "code": "LB9",
                "hsn": "8539",
                "unit": "PCS",
                "sale_price": 120,
                "purchase_price": 75,
                "tax_rate": 18,
                "stock_qty": 200,
                "low_stock_alert": 50,
            },
        ),
        post(
            "/api/items",
            {
                "name": "Ceiling Fan 1200mm",
                "code": "CF12",
                "hsn": "8414",
                "unit": "PCS",
                "sale_price": 2450,
                "purchase_price": 1800,
                "tax_rate": 18,
                "stock_qty": 25,
                "low_stock_alert": 5,
            },
        ),
        post(
            "/api/items",
            {
                "name": "Copper Wire 1.5mm (90m)",
                "code": "CW15",
                "hsn": "8544",
                "unit": "BOX",
                "sale_price": 1650,
                "purchase_price": 1300,
                "tax_rate": 18,
                "stock_qty": 6,
                "low_stock_alert": 10,
            },
        ),
        post(
            "/api/items",
            {
                "name": "Modular Switch",
                "code": "MS1",
                "hsn": "8536",
                "unit": "PCS",
                "sale_price": 45,
                "purchase_price": 28,
                "tax_rate": 18,
                "stock_qty": 500,
                "low_stock_alert": 100,
            },
        ),
        post(
            "/api/items",
            {
                "name": "Installation Service",
                "hsn": "9987",
                "unit": "NOS",
                "sale_price": 500,
                "tax_rate": 18,
                "track_stock": False,
            },
        ),
    ]

    def line(item, qty, rate_key="sale_price", discount=0):
        return {
            "item_id": item["id"],
            "name": item["name"],
            "hsn": item["hsn"],
            "qty": qty,
            "unit": item["unit"],
            "rate": item[rate_key],
            "discount_pct": discount,
            "tax_rate": item["tax_rate"],
        }

    today = date.today()

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    post(
        "/api/invoices",
        {
            "type": "purchase",
            "date": ago(150),
            "party_id": supplier["id"],
            "lines": [line(items[1], 20, "purchase_price"), line(items[0], 300, "purchase_price")],
            "amount_received": 30000,
            "payment_mode": "bank",
        },
    )
    for days, cust, lines, paid in [
        (140, 0, [line(items[0], 50), line(items[3], 100)], 5000),
        (110, 1, [line(items[1], 4, discount=5)], 0),
        (80, 0, [line(items[2], 3), line(items[4], 2)], 0),
        (50, 2, [line(items[1], 1), line(items[4], 1)], 3481),
        (20, 1, [line(items[0], 40), line(items[3], 60)], 2000),
        (6, 0, [line(items[1], 2), line(items[0], 20)], 0),
        (1, 2, [line(items[3], 12)], 0),
    ]:
        post(
            "/api/invoices",
            {
                "type": "sale",
                "date": ago(days),
                "due_date": (today - timedelta(days=days - 15)).isoformat(),
                "party_id": customers[cust]["id"],
                "lines": lines,
                "amount_received": paid,
                "payment_mode": "upi",
            },
        )
    post("/api/invoices", {"type": "sale", "date": ago(3), "lines": [line(items[0], 4)], "payment_mode": "cash"})
    post(
        "/api/invoices",
        {
            "type": "estimate",
            "date": ago(2),
            "party_id": customers[1]["id"],
            "lines": [line(items[1], 10, discount=8), line(items[4], 10)],
        },
    )

    post(
        "/api/payments",
        {"direction": "in", "party_id": customers[0]["id"], "date": ago(30), "amount": 8000, "mode": "bank"},
    )
    post(
        "/api/payments",
        {"direction": "out", "party_id": supplier["id"], "date": ago(25), "amount": 10000, "mode": "bank"},
    )

    for days, cat, amt in [
        (60, "Rent", 18000),
        (30, "Rent", 18000),
        (28, "Electricity", 2350),
        (15, "Transport", 900),
        (2, "Rent", 18000),
        (1, "Salary", 22000),
    ]:
        post("/api/expenses", {"category": cat, "date": ago(days), "amount": amt, "mode": "bank"})

    # Manual journal vouchers: capital, a cash deposit, and a discount written off a customer's balance.
    discount = post("/api/accounts", {"name": "Discount Allowed", "type": "expense"})
    for days, narration, lines in [
        (
            145,
            "Owner's capital introduced",
            [(sbi["id"], None, 100000, 0), (accounts["capital"]["id"], None, 0, 100000)],
        ),
        (
            35,
            "Cash deposited into HDFC",
            [(accounts["bank"]["id"], None, 10000, 0), (accounts["cash"]["id"], None, 0, 10000)],
        ),
        (
            10,
            "Discount allowed on settlement",
            [(discount["id"], None, 411, 0), (accounts["ar"]["id"], customers[0]["id"], 0, 411)],
        ),
    ]:
        post(
            "/api/journals",
            {
                "date": ago(days),
                "narration": narration,
                "lines": [{"account_id": a, "party_id": p, "debit": d, "credit": cr} for a, p, d, cr in lines],
            },
        )

    # A few edits, so the audit log has before/after changes to show.
    bulb = next(i for i in c.get("/api/items").json() if i["id"] == items[0]["id"])  # current stock, not opening
    c.put(f"/api/items/{bulb['id']}", json={**bulb, "sale_price": 125}).raise_for_status()
    c.put(
        f"/api/parties/{customers[2]['id']}",
        json={**customers[2], "phone": "9833300000", "address": "Indiranagar, Bengaluru"},
    ).raise_for_status()
    inv = next(i for i in c.get("/api/invoices", params={"type": "sale"}).json() if i["number"] == "INV-6")
    inv = c.get(f"/api/invoices/{inv['id']}").json()
    lines = [
        {k: l[k] for k in ("item_id", "name", "hsn", "qty", "unit", "rate", "discount_pct", "tax_rate")}
        for l in inv["lines"]
    ]
    lines[1]["qty"] = 25
    c.put(
        f"/api/invoices/{inv['id']}",
        json={
            "date": inv["date"],
            "due_date": inv["due_date"],
            "party_id": inv["party_id"],
            "lines": lines,
            "notes": "Customer asked for 5 more bulbs",
        },
    ).raise_for_status()

    # A sales return against the first invoice.
    first_sale = next(i for i in c.get("/api/invoices", params={"type": "sale"}).json() if i["number"] == "INV-1")
    post(
        "/api/invoices",
        {
            "type": "credit_note",
            "date": ago(125),
            "party_id": customers[0]["id"],
            "against_invoice_id": first_sale["id"],
            "notes": "5 bulbs returned: defective",
            "lines": [line(items[0], 5)],
        },
    )

    # Team: billing staff and the CA.
    for name, email, role in TEAM:
        post("/api/team", {"name": name, "email": email, "role": role, "password": PASSWORD})

    # Last month's purchases from Delta, then its GSTR-2B: one match, one amount mismatch, one bill missing.
    first_of_month = today.replace(day=1)
    last_month = first_of_month - timedelta(days=1)
    lm = lambda day: last_month.replace(day=day).isoformat()  # noqa: E731
    for number, day, qty in [("DD-0118", 4, 40), ("DD-0119", 12, 10), ("DD-0125", 25, 5)]:
        post(
            "/api/invoices",
            {
                "type": "purchase",
                "number": number,
                "date": lm(day),
                "party_id": supplier["id"],
                "lines": [line(items[3], qty * 10, "purchase_price")],
            },
        )

    def doc(num, day, taxable):
        tax = round(taxable * 0.09, 2)
        return {
            "inum": num,
            "dt": last_month.replace(day=day).strftime("%d-%m-%Y"),
            "val": round(taxable + 2 * tax),
            "typ": "R",
            "pos": "29",
            "rev": "N",
            "itcavl": "Y",
            "items": [{"num": 1, "rt": 18, "txval": taxable, "igst": 0, "cgst": tax, "sgst": tax, "cess": 0}],
        }

    gstr2b = {
        "data": {
            "gstin": business_gstin,
            "rtnprd": last_month.strftime("%m%Y"),
            "docdata": {
                "b2b": [
                    {
                        "ctin": supplier["gstin"],
                        "trdnm": "DELTA DISTRIBUTORS",
                        "inv": [doc("DD/118", 4, 11200), doc("DD/119", 12, 3080), doc("DD/121", 18, 4200)],
                    },
                ]
            },
        }
    }
    c.post(
        "/api/gst/2b/import", files={"file": ("GSTR2B_demo.json", json.dumps(gstr2b).encode(), "application/json")}
    ).raise_for_status()

    # An HDFC statement for the last 45 days: everything the books have (bar one uncleared cheque),
    # plus lines only the bank knows about.
    hdfc = accounts["bank"]["id"]
    start = today - timedelta(days=45)
    ledger = c.get(f"/api/reports/ledger/{hdfc}", params={"date_from": start.isoformat()}).json()
    rows, balance = [], ledger["opening"]
    uncleared = max((e for e in ledger["entries"] if e["credit"]), key=lambda e: e["date"], default=None)
    for e in ledger["entries"]:
        if e is uncleared:
            continue
        who = (e["party"] or e["against"] or "").upper()
        text = {
            "Receipt": f"UPI-{who[:14]}-{who.split()[0].lower()}@okhdfcbank-HDFC0000123-{e['date'].replace('-', '')}",
            "Payment": f"NEFT DR-HDFC0000123-{who}-NETBANK",
            "Expense": f"IMPS-{e['narration'][:20].upper()}-P2A",
        }.get(e["kind"], "CASH DEPOSIT BRANCH 0123" if e["debit"] else f"TRF {e['narration'][:24].upper()}")
        rows.append((e["date"], text, e["credit"], e["debit"]))
    for days, text, out_amt, in_amt in [
        (40, "SMS ALERT CHGS INCL GST", 17.7, 0),
        (30, "INT.PD:50100123456789:QTR", 0, 812),
        (18, "UPI-PATEL STORES-patel@okicici-ICIC0001-6023", 0, 1500),
        (9, "UPI-SWIGGY-swiggy@axisbank-UTIB0000-6099", 640, 0),
        (6, "ATW-512345XXXXXX1234-S1ANBG12-BANGALORE", 5000, 0),
        (3, "DEBIT CARD ANNUAL FEE", 590, 0),
    ]:
        rows.append(((today - timedelta(days=days)).isoformat(), text, out_amt, in_amt))
    rows.sort(key=lambda r: r[0])
    csv_lines = [
        "HDFC BANK Ltd.,,,,,,",
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance",
    ]
    for d, text, out_amt, in_amt in rows:
        balance = round(balance - out_amt + in_amt, 2)
        dd = date.fromisoformat(d).strftime("%d/%m/%y")
        csv_lines.append(f'{dd},"{text}",,{dd},{out_amt or ""},{in_amt or ""},{balance}')
    c.post(
        "/api/bank/import",
        data={"account_id": str(hdfc), "use_ai": "false"},
        files={"file": ("HDFC_statement.csv", "\n".join(csv_lines).encode(), "text/csv")},
    ).raise_for_status()

    print(
        f"Seeded demo business. Logins (password {PASSWORD}): {EMAIL} (owner), "
        + ", ".join(f"{e} ({r})" for _, e, r in TEAM)
    )


if __name__ == "__main__":
    main()
