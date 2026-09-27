import os

from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import client  # noqa: F401
from tests.test_roles_lock import _login, _member


def test_ca_sees_every_client_with_figures(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    client.post(
        "/api/invoices",
        json={
            "type": "sale",
            "date": "2026-01-10",
            "due_date": "2026-01-20",
            "party_id": party["id"],
            "lines": [{"name": "x", "qty": 1, "rate": 500}],
        },
    )
    ca = _member(client, "ca")
    ca.headers.pop("X-Business-Id")
    made = ca.post(
        "/api/clients",
        json={"business_name": "Second Client", "owner_name": "Owner", "owner_email": f"o-{os.urandom(3).hex()}@x.com"},
    )
    assert made.status_code == 201, made.text
    rows = {r["name"]: r for r in ca.get("/api/clients").json()["clients"]}
    assert set(rows) >= {"B", "Second Client"}
    b = rows["B"]
    assert b["role"] == "ca" and b["figures"]["receivable"] == 500 and b["figures"]["overdue"] == 500
    assert rows["Second Client"]["figures"]["cash_bank"] == 0 and rows["Second Client"]["members"] == 2


def test_staff_sees_no_figures(client):
    staff = _member(client, "staff")
    row = next(r for r in staff.get("/api/clients").json()["clients"] if r["role"] == "staff")
    assert row["figures"] is None


def test_add_client_creates_owner_login_with_ca_on_team(client):
    email = f"new-{os.urandom(3).hex()}@x.com"
    r = client.post(
        "/api/clients",
        json={
            "business_name": "New Co",
            "owner_name": "Nita",
            "owner_email": email,
            "gstin": "27AAPFU0939F1ZV",
            "my_role": "ca",
        },
    ).json()
    owner = _login(email, r["temporary_password"])
    me = owner.get("/api/auth/me").json()
    assert me["role"] == "owner" and me["business"]["name"] == "New Co" and me["business"]["state"] == "27-Maharashtra"
    roles = {m["email"]: m["role"] for m in owner.get("/api/team").json()}
    assert roles[email] == "owner" and "ca" in roles.values()
    # The client's owner could remove the CA at any time; and an existing Bahi user can't be claimed this way.
    assert (
        client.post("/api/clients", json={"business_name": "X", "owner_name": "Y", "owner_email": email}).status_code
        == 409
    )
    assert (
        client.post(
            "/api/clients",
            json={"business_name": "X", "owner_name": "Y", "owner_email": "z@x.com", "gstin": "27AAPFU0939F1ZX"},
        ).status_code
        == 400
    )


def test_clients_needs_login():
    assert TestClient(app).get("/api/clients").status_code == 401
