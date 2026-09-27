import os

from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import client  # noqa: F401  (owner of a fresh business)


def _login(email, password):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def _member(owner, role, password="secret123"):
    email = f"{role}-{os.urandom(3).hex()}@x.com"
    r = owner.post("/api/team", json={"name": role.title(), "email": email, "role": role, "password": password})
    assert r.status_code == 201, r.text
    member = _login(email, password)
    member.headers["X-Business-Id"] = str(owner.get("/api/business").json()["id"])
    return member


LINE = [{"name": "x", "qty": 1, "rate": 100}]


def test_staff_can_bill_but_not_delete_or_see_books(client):
    staff = _member(client, "staff")
    party = staff.post("/api/parties", json={"name": "P"}).json()
    sale = staff.post(
        "/api/invoices", json={"type": "sale", "date": "2026-03-01", "party_id": party["id"], "lines": LINE}
    )
    assert sale.status_code == 201
    assert staff.delete(f"/api/invoices/{sale.json()['id']}").status_code == 403
    assert staff.get("/api/reports/pnl").status_code == 403
    assert staff.get("/api/reports/dashboard").status_code == 200
    assert staff.get("/api/accounts").status_code == 403
    assert staff.get("/api/accounts", params={"kind": "cash_bank"}).status_code == 200  # payment forms need it
    assert staff.get("/api/audit").status_code == 403
    assert staff.post("/api/journals", json={"date": "2026-03-01", "lines": []}).status_code == 403
    assert staff.put("/api/business", json={"name": "Hijack"}).status_code == 403
    assert staff.get("/api/team").status_code == 403
    me = staff.get("/api/auth/me").json()
    assert me["role"] == "staff" and "accounting" not in me["permissions"] and not me["can_lock"]
    # The audit log names the staff member, not the owner.
    assert client.get("/api/audit", params={"entity_type": "sale"}).json()["items"][0]["user_name"] == "Staff"


def test_ca_reviews_books_and_posts_journals_but_not_invoices(client):
    ca = _member(client, "ca")
    assert ca.post("/api/invoices", json={"type": "sale", "date": "2026-03-01", "lines": LINE}).status_code == 403
    assert ca.get("/api/invoices").status_code == 200 and ca.get("/api/reports/balance-sheet").status_code == 200
    acc = {a["system_key"]: a for a in ca.get("/api/accounts").json()}
    r = ca.post(
        "/api/journals",
        json={
            "date": "2026-03-01",
            "narration": "Adj",
            "lines": [
                {"account_id": acc["cash"]["id"], "debit": 10},
                {"account_id": acc["capital"]["id"], "credit": 10},
            ],
        },
    )
    assert r.status_code == 201
    assert ca.put("/api/business/lock", json={"lock_date": "2026-03-31"}).json()["lock_date"] == "2026-03-31"


def test_accountant_can_delete_but_not_manage_team(client):
    acct = _member(client, "accountant")
    inv = acct.post("/api/invoices", json={"type": "purchase", "date": "2026-03-01", "lines": LINE}).json()
    assert acct.delete(f"/api/invoices/{inv['id']}").status_code == 204
    assert acct.get("/api/team").status_code == 403
    assert acct.put("/api/business/lock", json={"lock_date": "2026-03-31"}).status_code == 403


def test_switching_businesses(client):
    other_owner = TestClient(app)
    tok = other_owner.post(
        "/api/auth/register",
        json={
            "name": "O2",
            "email": f"o2-{os.urandom(3).hex()}@x.com",
            "password": "secret123",
            "business_name": "Second",
        },
    ).json()
    other_owner.headers["Authorization"] = f"Bearer {tok['access_token']}"
    second_id = other_owner.get("/api/business").json()["id"]
    # The first owner can't reach the second business until invited.
    client.headers["X-Business-Id"] = str(second_id)
    assert client.get("/api/parties").status_code == 403
    del client.headers["X-Business-Id"]
    my_email = client.get("/api/auth/me").json()["user"]["email"]
    added = other_owner.post("/api/team", json={"name": "ignored", "email": my_email, "role": "ca"})
    assert added.status_code == 201 and added.json()["temporary_password"] is None  # existing user, no new login
    names = {b["name"]: b["role"] for b in client.get("/api/auth/me").json()["businesses"]}
    assert names == {"B": "owner", "Second": "ca"}
    client.headers["X-Business-Id"] = str(second_id)
    assert client.get("/api/auth/me").json()["business"]["name"] == "Second"
    assert client.post("/api/parties", json={"name": "X"}).status_code == 403  # a CA only reads masters
    del client.headers["X-Business-Id"]


def test_team_rules(client):
    r = client.post("/api/team", json={"name": "New", "email": f"n-{os.urandom(3).hex()}@x.com", "role": "staff"})
    temp = r.json()["temporary_password"]
    assert temp and _login(r.json()["member"]["email"], temp).get("/api/auth/me").status_code == 200
    members = client.get("/api/team").json()
    owner = next(m for m in members if m["role"] == "owner")
    assert owner["is_you"]
    assert client.delete(f"/api/team/{owner['id']}").status_code == 400
    assert client.post("/api/team", json={"name": "x", "email": "y@x.com", "role": "owner"}).status_code == 400
    staff = next(m for m in members if m["role"] == "staff")
    assert client.put(f"/api/team/{staff['id']}", json={"role": "accountant"}).json()["role"] == "accountant"
    assert client.delete(f"/api/team/{staff['id']}").status_code == 204
    kinds = {e["action"] for e in client.get("/api/audit", params={"entity_type": "member"}).json()["items"]}
    assert kinds == {"create", "update", "delete"}


def test_password_change(client):
    email = client.get("/api/auth/me").json()["user"]["email"]
    assert (
        client.post("/api/auth/password", json={"current_password": "wrong", "new_password": "newpass123"}).status_code
        == 400
    )
    other_session = _login(email, "secret123")
    r = client.post("/api/auth/password", json={"current_password": "secret123", "new_password": "newpass123"})
    assert r.status_code == 200
    assert other_session.get("/api/auth/me").status_code == 401  # every other session is signed out
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"  # this one continues
    assert client.get("/api/auth/me").status_code == 200
    _login(email, "newpass123")


def test_period_lock(client):
    party = client.post("/api/parties", json={"name": "P"}).json()
    old = client.post(
        "/api/invoices", json={"type": "sale", "date": "2026-03-10", "party_id": party["id"], "lines": LINE}
    ).json()
    client.put("/api/business/lock", json={"lock_date": "2026-03-31"}).raise_for_status()

    body = {"type": "sale", "date": "2026-03-15", "party_id": party["id"], "lines": LINE}
    assert client.post("/api/invoices", json=body).status_code == 423
    assert client.post("/api/invoices", json={**body, "date": "2026-04-01"}).status_code == 201
    assert client.delete(f"/api/invoices/{old['id']}").status_code == 423
    upd = {"date": "2026-04-02", "party_id": party["id"], "lines": LINE}
    assert client.put(f"/api/invoices/{old['id']}", json=upd).status_code == 423  # can't move out of a locked month
    assert (
        client.post(
            "/api/payments", json={"direction": "in", "party_id": party["id"], "date": "2026-03-20", "amount": 5}
        ).status_code
        == 423
    )
    assert client.post("/api/expenses", json={"category": "Rent", "date": "2026-03-20", "amount": 5}).status_code == 423
    assert client.put(f"/api/parties/{party['id']}", json={"name": "P", "opening_balance": 50}).status_code == 423
    assert client.put(f"/api/parties/{party['id']}", json={"name": "P renamed"}).status_code == 200

    client.put("/api/business/lock", json={"lock_date": None}).raise_for_status()
    assert client.delete(f"/api/invoices/{old['id']}").status_code == 204
    changes = [
        e["changes"].get("lock_date")
        for e in client.get("/api/audit", params={"entity_type": "business"}).json()["items"]
    ]
    assert [None, "2026-03-31"] in changes and ["2026-03-31", None] in changes
