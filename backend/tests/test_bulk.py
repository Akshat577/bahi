from tests.test_api import client  # noqa: F401
from tests.test_roles_lock import _member

LINE = [{"name": "x", "qty": 1, "rate": 100}]


def _ids(rows, **match):
    return [r["id"] for r in rows if all(r.get(k) == v for k, v in match.items())]


def test_bulk_expenses_recategorise_move_and_delete(client):
    acc = {a["system_key"]: a for a in client.get("/api/accounts").json()}
    for amount in (100, 200, 300):
        client.post("/api/expenses", json={"category": "Misc", "date": "2026-05-01", "amount": amount, "mode": "cash"})
    ids = [e["id"] for e in client.get("/api/expenses").json()]
    r = client.post(
        "/api/expenses/bulk",
        json={"ids": ids, "action": "update", "category": "Courier", "account_id": acc["bank"]["id"]},
    ).json()
    assert r["done"] == 3
    rows = client.get("/api/expenses").json()
    assert {(e["category"], e["account_id"], e["mode"]) for e in rows} == {("Courier", acc["bank"]["id"], "bank")}
    pnl = {x["name"]: x["amount"] for x in client.get("/api/reports/pnl").json()["expenses"]}
    assert pnl.get("Courier") == 600 and "Misc" not in pnl
    assert client.post("/api/expenses/bulk", json={"ids": ids, "action": "update"}).status_code == 400
    assert client.post("/api/expenses/bulk", json={"ids": ids, "action": "delete"}).json()["done"] == 3


def test_bulk_parties_and_items(client):
    a = client.post("/api/parties", json={"name": "A"}).json()
    b = client.post("/api/parties", json={"name": "B"}).json()
    client.post("/api/invoices", json={"type": "sale", "date": "2026-05-01", "party_id": b["id"], "lines": LINE})
    r = client.post(
        "/api/parties/bulk",
        json={"ids": [a["id"], b["id"]], "action": "update", "party_type": "supplier", "state": "27-Maharashtra"},
    ).json()
    assert r["done"] == 2
    assert {(p["party_type"], p["state"]) for p in client.get("/api/parties").json()} == {
        ("supplier", "27-Maharashtra")
    }
    res = client.post("/api/parties/bulk", json={"ids": [a["id"], b["id"]], "action": "delete"}).json()
    assert res["done"] == 1 and "has transactions" in next(x["error"] for x in res["results"] if not x["ok"])

    items = [client.post("/api/items", json={"name": n, "tax_rate": 12}).json()["id"] for n in ("P", "Q")]
    assert (
        client.post(
            "/api/items/bulk",
            json={"ids": items, "action": "update", "tax_rate": 18, "unit": "BOX", "track_stock": False},
        ).json()["done"]
        == 2
    )
    assert {(i["tax_rate"], i["unit"], i["track_stock"]) for i in client.get("/api/items").json()} == {
        (18, "BOX", False)
    }
    assert client.post("/api/items/bulk", json={"ids": items, "action": "update", "tax_rate": 500}).status_code == 422
    assert client.post("/api/items/bulk", json={"ids": items, "action": "delete"}).json()["done"] == 2


def test_bulk_invoices_mark_paid_convert_delete(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    sale = lambda: client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-05-01", "party_id": party["id"], "lines": LINE}
    ).json()["id"]  # noqa: E731
    s1, s2 = sale(), sale()
    client.post(
        "/api/payments", json={"direction": "in", "invoice_id": s2, "date": "2026-05-02", "amount": 100}
    )  # s2 fully paid
    res = client.post(
        "/api/invoices/bulk", json={"ids": [s1, s2], "action": "mark_paid", "paid_on": "2026-05-10", "mode": "upi"}
    ).json()
    assert res["done"] == 1 and "already paid" in res["results"][1]["error"]
    inv = client.get(f"/api/invoices/{s1}").json()
    assert (
        inv["status"] == "paid" and inv["payments"][0]["date"] == "2026-05-10" and inv["payments"][0]["mode"] == "upi"
    )
    assert client.get(f"/api/parties/{party['id']}").json()["balance"] == 0

    ests = [
        client.post(
            "/api/invoices", json={"type": "estimate", "date": "2026-05-01", "party_id": party["id"], "lines": LINE}
        ).json()["id"]
        for _ in range(2)
    ]
    res = client.post("/api/invoices/bulk", json={"ids": [*ests, s1], "action": "convert"}).json()
    assert res["done"] == 2 and "Only estimates" in res["results"][2]["error"]
    assert len(client.get("/api/invoices", params={"type": "sale"}).json()) == 4

    client.put("/api/business/lock", json={"lock_date": "2026-05-05"})
    res = client.post("/api/invoices/bulk", json={"ids": [s1], "action": "delete"}).json()
    assert res["done"] == 0 and "locked" in res["results"][0]["error"]


def test_bulk_respects_roles(client):
    staff = _member(client, "staff")
    party = client.post("/api/parties", json={"name": "P"}).json()
    assert staff.post("/api/parties/bulk", json={"ids": [party["id"]], "action": "delete"}).status_code == 403
    assert (
        staff.post("/api/parties/bulk", json={"ids": [party["id"]], "action": "update", "state": "07-Delhi"}).json()[
            "done"
        ]
        == 1
    )
    s = client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-05-01", "party_id": party["id"], "lines": LINE}
    ).json()["id"]
    assert (
        staff.post("/api/invoices/bulk", json={"ids": [s], "action": "delete"}).json()["done"] == 0
    )  # no delete for staff
    ca = _member(client, "ca")
    assert ca.post("/api/invoices/bulk", json={"ids": [s], "action": "mark_paid"}).status_code == 403
    pay = client.post(
        "/api/payments", json={"direction": "in", "party_id": party["id"], "date": "2026-05-02", "amount": 5}
    ).json()
    assert staff.post("/api/payments/bulk-delete", json={"ids": [pay["id"]]}).status_code == 403
