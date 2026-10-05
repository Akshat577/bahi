"""Scanning a supplier's bill into a draft purchase. The AI is replaced by prepared answers."""

import pytest

from app.shared import ai
from tests.test_api import client  # noqa: F401
from tests.test_roles_lock import _member

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
GSTIN = "27AAPFU0939F1ZV"  # a valid Maharashtra GSTIN


def _bill(**over):
    bill = {
        "supplier": {"name": "Sharma Steel Pvt. Ltd.", "gstin": GSTIN, "state": "Maharashtra", "address": "Pune"},
        "invoice_number": "SS/2026/118",
        "invoice_date": "2026-09-03",
        "lines": [
            {"description": "MS Angle 40x40", "hsn": "7216", "quantity": 10, "unit": "kg", "rate": 100, "gst_rate": 18},
            {"description": "Cutting charges", "hsn": "9988", "quantity": 1, "rate": 50, "gst_rate": 17.9},
        ],
        "cgst": 94.5,
        "sgst": 94.5,
        "grand_total": 1239.0,
    }
    bill.update(over)
    return bill


@pytest.fixture()
def reads(monkeypatch):
    """Make the AI 'read' whatever bill the test sets."""
    box = {"bill": _bill()}
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "extract_bill", lambda raw, mime, business, gstin: box["bill"])
    return box


def scan(client, data=JPEG):
    return client.post("/api/invoices/scan-bill", files={"file": ("bill.jpg", data, "image/jpeg")})


def test_new_supplier_and_lines(client, reads):
    client.put("/api/business", json={"name": "B", "state": "27-Maharashtra"}).raise_for_status()
    r = scan(client)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["party_id"] is None and d["supplier"]["name"] == "Sharma Steel Pvt. Ltd."
    assert d["supplier"]["state"] == "27-Maharashtra" and d["place_of_supply"] == "27-Maharashtra"
    assert (d["number"], d["date"]) == ("SS/2026/118", "2026-09-03")
    assert [ln["tax_rate"] for ln in d["lines"]] == [18, 18]  # 17.9 snapped to the 18% slab
    assert d["lines"][0]["unit"] == "KG" and d["computed_total"] == 1239.0 == d["bill_total"]
    assert any("nearest slab" in w for w in d["warnings"])


def test_known_supplier_by_gstin_and_items_by_name(client, reads):
    party = client.post("/api/parties", json={"name": "Sharma Steel", "party_type": "supplier", "gstin": GSTIN}).json()
    item = client.post("/api/items", json={"name": "MS Angle 40x40", "unit": "KG", "tax_rate": 18}).json()
    d = scan(client).json()
    assert d["party_id"] == party["id"] and d["lines"][0]["item_id"] == item["id"]


def test_supplier_matched_by_name_when_no_gstin(client, reads):
    party = client.post("/api/parties", json={"name": "M/s Sharma Steel", "party_type": "supplier"}).json()
    reads["bill"] = _bill(supplier={"name": "SHARMA STEEL PRIVATE LIMITED"})
    assert scan(client).json()["party_id"] == party["id"]


def test_rates_including_gst_are_converted(client, reads):
    client.put("/api/business", json={"name": "B", "state": "27-Maharashtra"}).raise_for_status()
    reads["bill"] = _bill(
        lines=[{"description": "Paint 1L", "quantity": 2, "rate": 590, "gst_rate": 18}], grand_total=1180
    )
    d = scan(client).json()
    assert d["lines"][0]["rate"] == 500 and d["computed_total"] == 1180
    assert any("include GST" in w for w in d["warnings"])


def test_mismatched_total_is_flagged_not_hidden(client, reads):
    reads["bill"] = _bill(grand_total=5000)
    d = scan(client).json()
    assert any("bill's total is ₹5,000.00" in w for w in d["warnings"])


def test_igst_bill_is_interstate(client, reads):
    client.put("/api/business", json={"name": "B", "state": "29-Karnataka"}).raise_for_status()
    reads["bill"] = _bill(cgst=None, sgst=None, igst=189)
    d = scan(client).json()
    assert d["place_of_supply"] == "27-Maharashtra"


def test_duplicate_and_doubtful_values(client, reads):
    party = client.post("/api/parties", json={"name": "Sharma Steel", "party_type": "supplier", "gstin": GSTIN}).json()
    bill = client.post(
        "/api/invoices",
        json={
            "type": "purchase",
            "number": "SS/2026/118",
            "date": "2026-09-03",
            "party_id": party["id"],
            "lines": [{"name": "x", "qty": 1, "rate": 1}],
        },
    ).json()
    d = scan(client).json()
    assert d["duplicate"] == {"id": bill["id"], "number": "SS/2026/118"}
    reads["bill"] = _bill(
        supplier={"name": "X", "gstin": "27AAPFU0939F1ZX"}, invoice_date="03-09-2026", invoice_number=None
    )
    w = " ".join(scan(client).json()["warnings"])
    assert "doesn't check out" in w and "bill date" in w and "bill number" in w


def test_refusals(client, reads, monkeypatch):
    assert scan(client, b"just some text").status_code == 400  # not an image or PDF
    assert scan(client, JPEG + b"0" * (10 * 1024 * 1024)).status_code == 413
    reads["bill"] = _bill(lines=[])
    assert "Couldn't find any items" in scan(client).json()["detail"]
    reads["bill"] = _bill()
    assert scan(_member(client, "staff")).status_code == 200  # billing staff record purchases
    assert scan(_member(client, "ca")).status_code == 403  # a CA only reads purchases
    monkeypatch.setattr(ai, "available", lambda: False)
    assert scan(client).status_code == 503
