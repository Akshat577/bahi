import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.gst import compute_invoice  # noqa: E402


@pytest.fixture()
def client():
    c = TestClient(app)
    email = f"u{os.urandom(4).hex()}@x.com"
    r = c.post("/api/auth/register", json={"name": "A", "email": email, "password": "secret1", "business_name": "B"})
    assert r.status_code == 201
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    c.put("/api/business", json={"name": "B", "state": "29-Karnataka"}).raise_for_status()
    return c


def test_compute_intra_and_inter_state():
    lines = [{"qty": 3, "rate": 99.99, "discount_pct": 10, "tax_rate": 18}]
    intra = compute_invoice(lines, interstate=False)
    assert intra["subtotal"] == 269.97
    assert intra["tax_total"] == 48.59
    assert intra["cgst"] + intra["sgst"] == 48.59 and intra["igst"] == 0
    assert intra["total"] == 319 and intra["round_off"] == 0.44
    inter = compute_invoice(lines, interstate=True)
    assert inter["igst"] == 48.59 and inter["cgst"] == 0


def test_auth_required():
    assert TestClient(app).get("/api/parties").status_code == 401


def test_sale_flow_updates_stock_balance_and_status(client):
    party = client.post("/api/parties", json={"name": "Cust", "state": "27-Maharashtra"}).json()
    item = client.post("/api/items", json={"name": "Widget", "sale_price": 100, "tax_rate": 18, "stock_qty": 10}).json()
    line = {"item_id": item["id"], "name": "Widget", "qty": 2, "rate": 100, "tax_rate": 18}

    r = client.post("/api/invoices", json={"type": "sale", "date": "2026-01-10", "party_id": party["id"],
                                           "lines": [line], "amount_received": 100})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["number"] == "INV-1"
    assert inv["is_interstate"] and inv["igst"] == 36 and inv["total"] == 236
    assert inv["status"] == "partial" and inv["balance_due"] == 136
    assert client.get("/api/items").json()[0]["stock_qty"] == 8
    assert client.get(f"/api/parties/{party['id']}").json()["balance"] == 136

    # Paying the rest through the invoice settles it.
    r = client.post("/api/payments", json={"direction": "in", "invoice_id": inv["id"], "date": "2026-01-12", "amount": 136})
    assert r.status_code == 201, r.text
    assert client.get(f"/api/invoices/{inv['id']}").json()["status"] == "paid"
    assert client.get(f"/api/parties/{party['id']}").json()["balance"] == 0

    # Overpaying is refused.
    r = client.post("/api/payments", json={"direction": "in", "invoice_id": inv["id"], "date": "2026-01-12", "amount": 1})
    assert r.status_code == 400

    # Editing reverses old stock and applies the new quantity.
    r = client.put(f"/api/invoices/{inv['id']}", json={"date": "2026-01-10", "party_id": party["id"],
                                                        "lines": [{**line, "qty": 5}]})
    assert r.status_code == 200, r.text
    assert client.get("/api/items").json()[0]["stock_qty"] == 5

    # Deleting restores stock and removes the payments with it.
    assert client.delete(f"/api/invoices/{inv['id']}").status_code == 204
    assert client.get("/api/items").json()[0]["stock_qty"] == 10
    assert client.get("/api/payments").json() == []
    assert client.get(f"/api/parties/{party['id']}").json()["balance"] == 0


def test_estimate_converts_once_and_does_not_move_stock(client):
    item = client.post("/api/items", json={"name": "W", "sale_price": 50, "stock_qty": 4}).json()
    est = client.post("/api/invoices", json={"type": "estimate", "date": "2026-02-01",
                                             "lines": [{"item_id": item["id"], "name": "W", "qty": 3, "rate": 50}]}).json()
    assert est["number"] == "EST-1"
    assert client.get("/api/items").json()[0]["stock_qty"] == 4
    sale = client.post(f"/api/invoices/{est['id']}/convert")
    assert sale.status_code == 201 and sale.json()["type"] == "sale"
    assert client.get("/api/items").json()[0]["stock_qty"] == 1
    assert client.post(f"/api/invoices/{est['id']}/convert").status_code == 409


def test_cash_sale_is_settled_and_numbers_are_unique(client):
    line = {"name": "Misc", "qty": 1, "rate": 10}
    r = client.post("/api/invoices", json={"type": "sale", "number": "INV-2", "date": "2026-03-01", "lines": [line]})
    assert r.json()["status"] == "paid"
    assert client.post("/api/invoices", json={"type": "sale", "number": "INV-2", "date": "2026-03-01",
                                              "lines": [line]}).status_code == 409
    # Auto numbering skips INV-2 because it was used by hand.
    nums = [client.post("/api/invoices", json={"type": "sale", "date": "2026-03-01", "lines": [line]}).json()["number"]
            for _ in range(2)]
    assert nums == ["INV-1", "INV-3"]


def test_businesses_are_isolated(client):
    party = client.post("/api/parties", json={"name": "Mine"}).json()
    other = TestClient(app)
    tok = other.post("/api/auth/register", json={"name": "O", "email": "other@x.com", "password": "secret1",
                                                 "business_name": "O"}).json()["access_token"]
    other.headers["Authorization"] = f"Bearer {tok}"
    assert other.get(f"/api/parties/{party['id']}").status_code == 404
    assert other.get("/api/parties").json() == []


def test_reports(client):
    client.post("/api/invoices", json={"type": "sale", "date": "2026-03-01",
                                       "lines": [{"name": "A", "qty": 1, "rate": 1000, "tax_rate": 18}]})
    client.post("/api/expenses", json={"category": "Rent", "date": "2026-03-02", "amount": 300})
    gst = client.get("/api/reports/gst", params={"date_from": "2026-03-01", "date_to": "2026-03-31"}).json()
    assert gst["outward_total"]["cgst"] == 90 and gst["outward_total"]["sgst"] == 90
    pnl = client.get("/api/reports/pnl", params={"date_from": "2026-03-01", "date_to": "2026-03-31"}).json()
    assert pnl["net_profit"] == 700
    assert client.get("/api/reports/dashboard").status_code == 200


def _audit(client, **params):
    return client.get("/api/audit", params=params).json()


def test_audit_tracks_party_lifecycle(client):
    party = client.post("/api/parties", json={"name": "Acme", "phone": "111"}).json()
    body = {"name": "Acme", "phone": "222", "address": "New street"}
    client.put(f"/api/parties/{party['id']}", json=body)
    client.put(f"/api/parties/{party['id']}", json=body)  # no change: not logged
    client.delete(f"/api/parties/{party['id']}")

    log = _audit(client, entity_type="party", entity_id=party["id"])
    assert log["total"] == 3
    delete, update, create = log["items"]  # newest first
    assert [create["action"], update["action"], delete["action"]] == ["create", "update", "delete"]
    assert create["changes"]["phone"] == [None, "111"]
    assert update["changes"] == {"phone": ["111", "222"], "address": [None, "New street"]}
    assert delete["changes"]["phone"] == ["222", None]
    assert update["user_name"] == "A" and update["label"] == "Acme"
    assert not update["exists"] and update["created_at"].endswith("Z")


def test_audit_invoice_edit_shows_line_and_total_changes(client):
    line = {"name": "Bolt", "qty": 2, "rate": 10, "tax_rate": 18}
    inv = client.post("/api/invoices", json={"type": "sale", "date": "2026-04-01", "lines": [line]}).json()
    client.put(f"/api/invoices/{inv['id']}", json={"date": "2026-04-01", "notes": "rush",
                                                    "lines": [{**line, "qty": 3}]})
    update = _audit(client, entity_type="sale", entity_id=inv["id"], action="update")["items"][0]
    assert update["changes"]["lines"] == [["Bolt: 2 × ₹10, GST 18%"], ["Bolt: 3 × ₹10, GST 18%"]]
    assert update["changes"]["total"] == [24, 35]
    assert update["changes"]["notes"] == [None, "rush"]
    assert update["exists"]


def test_audit_payments_and_failed_requests(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    pay = client.post("/api/payments", json={"direction": "in", "party_id": party["id"], "date": "2026-04-02",
                                             "amount": 50}).json()
    create = _audit(client, entity_type="payment")["items"][0]
    assert create["changes"]["party"] == [None, "P"] and create["label"] == "₹50.00 from P"
    # A refused request leaves no trace.
    assert client.delete(f"/api/parties/{party['id']}").status_code == 409
    assert _audit(client, entity_type="party", action="delete")["total"] == 0
    client.delete(f"/api/payments/{pay['id']}")
    assert _audit(client, entity_type="payment", action="delete")["total"] == 1


def test_audit_is_per_business(client):
    client.post("/api/parties", json={"name": "Secret"})
    other = TestClient(app)
    tok = other.post("/api/auth/register", json={"name": "O", "email": "audit-other@x.com", "password": "secret1",
                                                 "business_name": "O"}).json()["access_token"]
    other.headers["Authorization"] = f"Bearer {tok}"
    assert _audit(other)["total"] == 0
