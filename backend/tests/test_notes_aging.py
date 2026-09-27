from datetime import date, timedelta

from tests.test_api import client  # noqa: F401


def _setup(client):
    party = client.post("/api/parties", json={"name": "Cust", "state": "29-Karnataka"}).json()
    item = client.post(
        "/api/items", json={"name": "W", "sale_price": 100, "purchase_price": 60, "tax_rate": 18, "stock_qty": 10}
    ).json()
    line = {"item_id": item["id"], "name": "W", "qty": 4, "rate": 100, "tax_rate": 18}
    sale = client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-02-01", "party_id": party["id"], "lines": [line]}
    ).json()  # 400 + 72 = 472
    return party, item, line, sale


def test_credit_note_reverses_sale(client):
    party, item, line, sale = _setup(client)
    r = client.post(
        "/api/invoices",
        json={
            "type": "credit_note",
            "date": "2026-02-05",
            "party_id": party["id"],
            "against_invoice_id": sale["id"],
            "lines": [{**line, "qty": 1}],
        },
    )
    assert r.status_code == 201, r.text
    cn = r.json()
    assert (
        cn["number"] == "CN-1"
        and cn["total"] == 118
        and cn["status"] == "issued"
        and cn["against_number"] == sale["number"]
    )

    assert client.get("/api/items").json()[0]["stock_qty"] == 7  # 10 − 4 sold + 1 returned
    inv = client.get(f"/api/invoices/{sale['id']}").json()
    assert inv["credited"] == 118 and inv["balance_due"] == 354
    assert [a["number"] for a in inv["adjustments"]] == ["CN-1"]
    assert client.get(f"/api/parties/{party['id']}").json()["balance"] == 354

    pnl = client.get("/api/reports/pnl", params={"date_from": "2026-02-01", "date_to": "2026-02-28"}).json()
    assert (pnl["sales"], pnl["sales_returns"], pnl["net_sales"]) == (400, 100, 300)
    gst = client.get("/api/reports/gst", params={"date_from": "2026-02-01", "date_to": "2026-02-28"}).json()
    assert gst["outward_total"]["total_tax"] == 54  # 72 − 18
    assert client.get("/api/reports/balance-sheet", params={"as_of": "2026-02-28"}).json()["balanced"]
    kinds = [e["kind"] for e in client.get(f"/api/parties/{party['id']}/ledger").json()["entries"]]
    assert kinds == ["Sale", "Credit note"]
    # Payments go through the party, not the note.
    bad = client.post(
        "/api/payments", json={"direction": "out", "invoice_id": cn["id"], "date": "2026-02-06", "amount": 1}
    )
    assert bad.status_code == 400


def test_note_rules(client):
    party, item, line, sale = _setup(client)
    other = client.post("/api/parties", json={"name": "Other"}).json()
    base = {"type": "credit_note", "date": "2026-02-05", "lines": [line]}
    assert "Pick the party" in client.post("/api/invoices", json=base).json()["detail"]
    r = client.post("/api/invoices", json={**base, "party_id": other["id"], "against_invoice_id": sale["id"]})
    assert "different party" in r.json()["detail"]
    r = client.post(
        "/api/invoices", json={**base, "type": "debit_note", "party_id": party["id"], "against_invoice_id": sale["id"]}
    )
    assert "against a purchase" in r.json()["detail"]


def test_debit_note_reduces_payable_and_stock(client):
    supplier = client.post("/api/parties", json={"name": "Sup", "party_type": "supplier"}).json()
    item = client.post("/api/items", json={"name": "P", "purchase_price": 50, "stock_qty": 0}).json()
    line = {"item_id": item["id"], "name": "P", "qty": 10, "rate": 50}
    bill = client.post(
        "/api/invoices", json={"type": "purchase", "date": "2026-02-01", "party_id": supplier["id"], "lines": [line]}
    ).json()
    dn = client.post(
        "/api/invoices",
        json={
            "type": "debit_note",
            "date": "2026-02-02",
            "party_id": supplier["id"],
            "against_invoice_id": bill["id"],
            "lines": [{**line, "qty": 2}],
        },
    ).json()
    assert dn["number"] == "DN-1"
    assert client.get("/api/items").json()[0]["stock_qty"] == 8
    assert client.get(f"/api/parties/{supplier['id']}").json()["balance"] == -400
    assert client.get(f"/api/invoices/{bill['id']}").json()["balance_due"] == 400
    tb = client.get("/api/reports/trial-balance", params={"as_of": "2026-02-28"}).json()
    assert tb["balanced"] and {"Purchase Returns"} <= {r["name"] for r in tb["rows"]}


def test_aging_buckets_and_unallocated(client):
    party = client.post("/api/parties", json={"name": "Late", "phone": "9000000000", "opening_balance": 1000}).json()
    today = date.today()
    for days_ago, amount in [(5, 100), (45, 200), (120, 300)]:
        d = (today - timedelta(days=days_ago + 15)).isoformat()
        due = (today - timedelta(days=days_ago)).isoformat()
        client.post(
            "/api/invoices",
            json={
                "type": "sale",
                "date": d,
                "due_date": due,
                "party_id": party["id"],
                "lines": [{"name": "x", "qty": 1, "rate": amount}],
            },
        )
    future = (today + timedelta(days=10)).isoformat()
    client.post(
        "/api/invoices",
        json={
            "type": "sale",
            "date": today.isoformat(),
            "due_date": future,
            "party_id": party["id"],
            "lines": [{"name": "x", "qty": 1, "rate": 50}],
        },
    )
    client.post(
        "/api/payments", json={"direction": "in", "party_id": party["id"], "date": today.isoformat(), "amount": 400}
    )

    report = client.get("/api/reports/aging").json()
    row = next(r for r in report["rows"] if r["name"] == "Late")
    assert (row["current"], row["d1_30"], row["d31_60"], row["d61_90"], row["d90"]) == (50, 100, 200, 0, 300)
    assert row["total"] == 1250  # 1,000 opening + 650 invoiced − 400 received on account
    assert row["unallocated"] == 600 and row["overdue"] == 600 and row["oldest_days"] == 120
    assert report["totals"]["total"] == 1250
    assert client.get("/api/reports/aging", params={"kind": "payable"}).json()["rows"] == []

    stamped = client.post(f"/api/parties/{party['id']}/reminded").json()["last_reminded_at"]
    assert stamped.endswith("Z")
