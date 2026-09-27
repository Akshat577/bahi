"""An action is saved whole or not at all, and links between records stay consistent."""

import json

from tests.test_api import client  # noqa: F401
from tests.test_bank import _setup, _upload
from tests.test_gst import _2b, _business, _fix
from tests.test_roles_lock import _member

LINE = [{"name": "x", "qty": 1, "rate": 100}]


def _lines(client, bank_id, **params):
    return client.get("/api/bank/lines", params={"account_id": bank_id, **params}).json()["lines"]


def test_failed_bank_booking_leaves_nothing_behind(client):
    acc, bank, sharma, delta = _setup(client)
    _upload(client, bank["id"])
    line = next(l for l in _lines(client, bank["id"]) if l["description"].startswith("SMS"))
    payments_before = len(client.get("/api/payments").json())
    # A party from nowhere: validation fails inside the booking.
    res = client.post(
        "/api/bank/book", json={"items": [{"id": 0, "line_id": line["id"], "kind": "payment", "party_id": 999999}]}
    ).json()
    assert res["done"] == 0 and "not found" in res["results"][0]["error"]
    assert len(client.get("/api/payments").json()) == payments_before
    assert next(l for l in _lines(client, bank["id"]) if l["id"] == line["id"])["status"] == "unmatched"


def test_deleting_a_matched_entry_sends_the_line_back(client):
    acc, bank, sharma, delta = _setup(client)
    _upload(client, bank["id"])
    matched = next(l for l in _lines(client, bank["id"]) if l["status"] == "matched")
    assert matched["match_type"] == "payment"
    client.delete(f"/api/payments/{matched['match_id']}").raise_for_status()
    again = next(l for l in _lines(client, bank["id"]) if l["id"] == matched["id"])
    assert again["status"] == "unmatched" and again["match_id"] is None


def test_estimate_converts_once_in_one_transaction(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    est = client.post(
        "/api/invoices", json={"type": "estimate", "date": "2026-06-01", "party_id": party["id"], "lines": LINE}
    ).json()
    res = client.post("/api/invoices/bulk", json={"ids": [est["id"], est["id"]], "action": "convert"}).json()
    assert res["done"] == 1  # duplicate ids collapse; and a second attempt is refused
    assert client.post(f"/api/invoices/{est['id']}/convert").status_code == 409
    assert len(client.get("/api/invoices", params={"type": "sale"}).json()) == 1


def test_invoice_delete_respects_its_payments_lock(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    inv = client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-07-10", "party_id": party["id"], "lines": LINE}
    ).json()
    client.post("/api/payments", json={"direction": "in", "invoice_id": inv["id"], "date": "2026-06-30", "amount": 50})
    client.put("/api/business/lock", json={"lock_date": "2026-06-30"})
    assert client.delete(f"/api/invoices/{inv['id']}").status_code == 423  # its payment sits in the locked month


def test_amount_paid_follows_the_payments(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    inv = client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-06-01", "party_id": party["id"], "lines": LINE}
    ).json()
    ids = [
        client.post(
            "/api/payments", json={"direction": "in", "invoice_id": inv["id"], "date": "2026-06-02", "amount": a}
        ).json()["id"]
        for a in (30, 20)
    ]
    assert client.get(f"/api/invoices/{inv['id']}").json()["amount_paid"] == 50
    client.delete(f"/api/payments/{ids[0]}")
    assert client.get(f"/api/invoices/{inv['id']}").json()["amount_paid"] == 20


def test_2b_bill_and_new_supplier_are_saved_together(client):
    me = _business(client)
    supplier = _fix("29AAACS9999S1Z")
    up = client.post(
        "/api/gst/2b/import", files={"file": ("2b.json", json.dumps(_2b(me, supplier)).encode(), "application/json")}
    ).json()
    key = next(r["key"] for r in client.get(f"/api/gst/2b/{up['id']}").json()["rows"] if r["number"] == "S/0004")
    client.put("/api/business/lock", json={"lock_date": "2026-04-30"})  # the bill's date is locked, so it fails
    assert client.post(f"/api/gst/2b/{up['id']}/create-bill", json={"key": key}).status_code == 423
    assert client.get("/api/parties").json() == []  # no orphan supplier left behind


def test_ca_books_transfers_but_not_receipts(client):
    acc, bank, sharma, delta = _setup(client)
    _upload(client, bank["id"])
    ca = _member(client, "ca")
    lines = _lines(client, bank["id"])
    receipt = next(l for l in lines if l["description"].startswith("UPI-SHARMA"))
    atm = next(l for l in lines if l["description"].startswith("ATW"))
    r = ca.post(
        "/api/bank/book", json={"items": [{"line_id": receipt["id"], "kind": "receipt", "party_id": sharma["id"]}]}
    ).json()
    assert r["done"] == 0 and "can't change payments" in r["results"][0]["error"]
    r = ca.post(
        "/api/bank/book", json={"items": [{"line_id": atm["id"], "kind": "transfer", "account_id": acc["cash"]["id"]}]}
    ).json()
    assert r["done"] == 1
