"""Create a demo account with sample data: demo@bahi.app / demo1234.

Run from the backend folder: python seed.py  (use --reset to wipe the demo account first)
"""

import sys
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import User

EMAIL, PASSWORD = "demo@bahi.app", "demo1234"


def main() -> None:
    db = SessionLocal()
    existing = db.query(User).filter_by(email=EMAIL).first()
    if existing and "--reset" not in sys.argv:
        print(f"Demo account already exists ({EMAIL}). Pass --reset to recreate it.")
        return
    if existing:
        db.delete(existing)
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

    c.put("/api/business", json={
        "name": "Kumar Electronics", "gstin": "29ABCDE1234F1Z5", "phone": "9876543210", "email": EMAIL,
        "address": "12, MG Road, Bengaluru 560001", "state": "29-Karnataka",
        "bank_details": "HDFC Bank · A/c 50100123456789 · IFSC HDFC0001234",
        "terms": "Goods once sold will not be taken back. Payment due within 15 days.",
        "sale_prefix": "INV-", "estimate_prefix": "EST-", "purchase_prefix": "PUR-",
    }).raise_for_status()

    customers = [
        post("/api/parties", {"name": "Sharma Traders", "phone": "9811111111", "gstin": "29AAACS1111A1Z1",
                              "state": "29-Karnataka", "address": "Jayanagar, Bengaluru"}),
        post("/api/parties", {"name": "Patel Stores", "phone": "9822222222", "state": "27-Maharashtra",
                              "gstin": "27AAACP2222B1Z2", "address": "Andheri, Mumbai"}),
        post("/api/parties", {"name": "Anita Rao", "phone": "9833333333", "state": "29-Karnataka"}),
    ]
    supplier = post("/api/parties", {"name": "Delta Distributors", "party_type": "supplier", "phone": "9844444444",
                                     "gstin": "29AAACD4444C1Z4", "state": "29-Karnataka", "opening_balance": -15000})

    items = [
        post("/api/items", {"name": "LED Bulb 9W", "code": "LB9", "hsn": "8539", "unit": "PCS", "sale_price": 120,
                            "purchase_price": 75, "tax_rate": 18, "stock_qty": 200, "low_stock_alert": 50}),
        post("/api/items", {"name": "Ceiling Fan 1200mm", "code": "CF12", "hsn": "8414", "unit": "PCS",
                            "sale_price": 2450, "purchase_price": 1800, "tax_rate": 18, "stock_qty": 25,
                            "low_stock_alert": 5}),
        post("/api/items", {"name": "Copper Wire 1.5mm (90m)", "code": "CW15", "hsn": "8544", "unit": "BOX",
                            "sale_price": 1650, "purchase_price": 1300, "tax_rate": 18, "stock_qty": 6,
                            "low_stock_alert": 10}),
        post("/api/items", {"name": "Modular Switch", "code": "MS1", "hsn": "8536", "unit": "PCS", "sale_price": 45,
                            "purchase_price": 28, "tax_rate": 18, "stock_qty": 500, "low_stock_alert": 100}),
        post("/api/items", {"name": "Installation Service", "hsn": "9987", "unit": "NOS", "sale_price": 500,
                            "tax_rate": 18, "track_stock": False}),
    ]

    def line(item, qty, rate_key="sale_price", discount=0):
        return {"item_id": item["id"], "name": item["name"], "hsn": item["hsn"], "qty": qty, "unit": item["unit"],
                "rate": item[rate_key], "discount_pct": discount, "tax_rate": item["tax_rate"]}

    today = date.today()
    ago = lambda days: (today - timedelta(days=days)).isoformat()

    post("/api/invoices", {"type": "purchase", "date": ago(150), "party_id": supplier["id"],
                           "lines": [line(items[1], 20, "purchase_price"), line(items[0], 300, "purchase_price")],
                           "amount_received": 30000, "payment_mode": "bank"})
    for days, cust, lines, paid in [
        (140, 0, [line(items[0], 50), line(items[3], 100)], 5000),
        (110, 1, [line(items[1], 4, discount=5)], 0),
        (80, 0, [line(items[2], 3), line(items[4], 2)], 0),
        (50, 2, [line(items[1], 1), line(items[4], 1)], 3481),
        (20, 1, [line(items[0], 40), line(items[3], 60)], 2000),
        (6, 0, [line(items[1], 2), line(items[0], 20)], 0),
        (1, 2, [line(items[3], 12)], 0),
    ]:
        post("/api/invoices", {"type": "sale", "date": ago(days), "due_date": (today - timedelta(days=days - 15)).isoformat(),
                               "party_id": customers[cust]["id"], "lines": lines, "amount_received": paid,
                               "payment_mode": "upi"})
    post("/api/invoices", {"type": "sale", "date": ago(3), "lines": [line(items[0], 4)], "payment_mode": "cash"})
    post("/api/invoices", {"type": "estimate", "date": ago(2), "party_id": customers[1]["id"],
                           "lines": [line(items[1], 10, discount=8), line(items[4], 10)]})

    post("/api/payments", {"direction": "in", "party_id": customers[0]["id"], "date": ago(30), "amount": 8000, "mode": "bank"})
    post("/api/payments", {"direction": "out", "party_id": supplier["id"], "date": ago(25), "amount": 10000, "mode": "bank"})

    for days, cat, amt in [(60, "Rent", 18000), (30, "Rent", 18000), (28, "Electricity", 2350),
                           (15, "Transport", 900), (2, "Rent", 18000), (1, "Salary", 22000)]:
        post("/api/expenses", {"category": cat, "date": ago(days), "amount": amt, "mode": "bank"})

    # A few edits, so the audit log has before/after changes to show.
    bulb = next(i for i in c.get("/api/items").json() if i["id"] == items[0]["id"])  # current stock, not opening
    c.put(f"/api/items/{bulb['id']}", json={**bulb, "sale_price": 125}).raise_for_status()
    c.put(f"/api/parties/{customers[2]['id']}", json={**customers[2], "phone": "9833300000",
                                                       "address": "Indiranagar, Bengaluru"}).raise_for_status()
    inv = next(i for i in c.get("/api/invoices", params={"type": "sale"}).json() if i["number"] == "INV-6")
    inv = c.get(f"/api/invoices/{inv['id']}").json()
    lines = [{k: l[k] for k in ("item_id", "name", "hsn", "qty", "unit", "rate", "discount_pct", "tax_rate")}
             for l in inv["lines"]]
    lines[1]["qty"] = 25
    c.put(f"/api/invoices/{inv['id']}", json={"date": inv["date"], "due_date": inv["due_date"],
                                               "party_id": inv["party_id"], "lines": lines,
                                               "notes": "Customer asked for 5 more bulbs"}).raise_for_status()

    print(f"Seeded demo account: {EMAIL} / {PASSWORD}")


if __name__ == "__main__":
    main()
