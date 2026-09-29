import json

import httpx

from app.core.config import settings
from app.routers.gstin import service as gstin_lookup
from tests.test_api import client  # noqa: F401
from tests.test_gst import _fix

GSTIN = _fix("27AAACK1234K1Z")  # a valid-format Maharashtra company GSTIN
PROVIDER_REPLY = {
    "success": True,
    "gstin": GSTIN,
    "data": {
        "gstin": GSTIN,
        "legal_name": "KUMAR HARDWARE MART PRIVATE LIMITED",
        "trade_name": "KUMAR HARDWARE MART",
        "status": "Active",
        "taxpayer_type": "Regular",
        "business_constitution": "Private Limited Company",
        "registration_date": "2018-04-12",
        "cancellation_date": None,
        "state_code": "27",
        "address": "Shop 4, Lamington Road, Grant Road East, Mumbai",
        "city": "Mumbai",
        "address_details": {"pincode": "400007"},
        "pincode": "400007",
    },
}


def _provider(monkeypatch, status=200, body=PROVIDER_REPLY):
    calls = []

    def fake_get(url, headers, timeout):
        calls.append((url, headers["x-api-key"]))
        return httpx.Response(status, content=json.dumps(body).encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(settings, "GSTIN_API_KEY", "gak_test")
    monkeypatch.setattr(gstin_lookup.httpx, "get", fake_get)
    return calls


def test_live_lookup_fills_details_and_caches(client, monkeypatch):
    calls = _provider(monkeypatch)
    r = client.get(f"/api/gstin/{GSTIN.lower()}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["legal_name"] == "KUMAR HARDWARE MART PRIVATE LIMITED" and d["trade_name"] == "KUMAR HARDWARE MART"
    assert d["state"] == "27-Maharashtra" and d["pincode"] == "400007" and d["status"] == "Active"
    assert d["pan"] == GSTIN[2:12] and d["entity_type"] == "Company" and d["source"] == "gst" and not d["cached"]
    assert calls == [(settings.GSTIN_API_URL + GSTIN, "gak_test")]

    assert client.get(f"/api/gstin/{GSTIN}").json()["cached"] is True
    assert len(calls) == 1  # served from cache: no second credit spent
    client.get(f"/api/gstin/{GSTIN}", params={"refresh": "true"})
    assert len(calls) == 2


def test_invalid_gstin_never_calls_provider(client, monkeypatch):
    calls = _provider(monkeypatch)
    r = client.get(f"/api/gstin/{GSTIN[:-1]}X")
    assert r.status_code == 400 and "check digit" in r.json()["detail"] and calls == []


def test_provider_errors_are_readable(client, monkeypatch):
    other = _fix("29AAACZ9999Z1Z")
    calls = _provider(monkeypatch, 404, {"success": False, "error": "not found"})
    assert "isn't registered" in client.get(f"/api/gstin/{other}").json()["detail"]
    assert "isn't registered" in client.get(f"/api/gstin/{other}").json()["detail"]
    assert len(calls) == 1  # the "not registered" answer is remembered
    other = _fix("29AAACZ8888Z1Z")
    _provider(monkeypatch, 402, {"success": False, "error": "out of credits"})
    r = client.get(f"/api/gstin/{other}")
    assert r.status_code == 503 and "out of credits" in r.json()["detail"]


def test_offline_fallback_and_existing_party(client):
    assert client.get("/api/gstin/status").json() == {"live": False}
    d = client.get(f"/api/gstin/{GSTIN}").json()
    assert d["source"] == "offline" and d["state"] == "27-Maharashtra" and d["entity_type"] == "Company"
    assert d.get("legal_name") is None and d["existing_party"] is None
    party = client.post("/api/parties", json={"name": "Kumar", "gstin": GSTIN}).json()
    assert client.get(f"/api/gstin/{GSTIN}").json()["existing_party"] == {"id": party["id"], "name": "Kumar"}


def test_offline_uses_gstr2b_trade_name(client):
    from tests.test_gst import _2b, _business

    me = _business(client)
    supplier = _fix("29AAACS9999S1Z")
    client.post(
        "/api/gst/2b/import", files={"file": ("2b.json", json.dumps(_2b(me, supplier)).encode(), "application/json")}
    )
    d = client.get(f"/api/gstin/{supplier}").json()
    assert d["source"] == "gstr2b" and d["trade_name"] == "SUPPLIER CO"


def test_ca_cannot_spend_lookups(client):
    from tests.test_roles_lock import _member

    ca = _member(client, "ca")
    assert ca.get(f"/api/gstin/{GSTIN}").status_code == 403
