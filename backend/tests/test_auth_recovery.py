"""Forgot password, email verification and Sign in with Google."""

import os
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.routers.auth import google as google_auth
from app.shared import mail
from tests.test_roles_lock import _login


@pytest.fixture()
def outbox(monkeypatch):
    """Captures the links that would have been emailed."""
    sent = []
    monkeypatch.setattr(mail, "send_reset", lambda email, name, token: sent.append(("reset", email, token)))
    monkeypatch.setattr(mail, "send_verify", lambda email, name, token: sent.append(("verify", email, token)))
    return sent


def _register(c, password="secret123"):
    email = f"r{os.urandom(4).hex()}@x.com"
    r = c.post("/api/auth/register", json={"name": "R", "email": email, "password": password, "business_name": "B"})
    return email, r


def test_forgot_password_resets_once_and_signs_out_everywhere(outbox):
    c = TestClient(app)
    email, r = _register(c)
    old_session = r.json()["access_token"]
    outbox.clear()
    # Same answer for a stranger's address: nobody learns who uses Bahi.
    assert c.post("/api/auth/forgot", json={"email": "nobody@x.com"}).json() == {"ok": True}
    assert c.post("/api/auth/forgot", json={"email": email.upper()}).json() == {"ok": True}
    assert [(k, e) for k, e, _ in outbox] == [("reset", email)]
    token = outbox[0][2]

    # A link token is never a login token.
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert c.post("/api/auth/reset", json={"token": token, "new_password": "short"}).status_code == 422
    r = c.post("/api/auth/reset", json={"token": token, "new_password": "brandnew123"})
    assert r.status_code == 200 and r.json()["user"]["email_verified"] is True
    assert c.post("/api/auth/reset", json={"token": token, "new_password": "again12345"}).status_code == 400  # used
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {old_session}"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": email, "password": "secret123"}).status_code == 401
    _login(email, "brandnew123")


def test_link_tokens_are_checked(outbox):
    c = TestClient(app)
    email, _ = _register(c)
    verify_token = outbox[-1][2]
    for bad in ("nonsense", verify_token, verify_token[:-3] + "abc"):  # garbage, wrong purpose, tampered
        assert c.post("/api/auth/reset", json={"token": bad, "new_password": "brandnew123"}).status_code == 400


def test_email_verification(outbox):
    c = TestClient(app)
    email, r = _register(c)
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    assert r.json()["user"]["email_verified"] is False
    assert outbox == [("verify", email, outbox[0][2])]
    assert c.post("/api/auth/verify-email/resend").json()["sent"] is True
    r = TestClient(app).post("/api/auth/verify-email", json={"token": outbox[-1][2]})
    assert r.json() == {"ok": True, "email": email}
    assert c.get("/api/auth/me").json()["user"]["email_verified"] is True
    assert c.post("/api/auth/verify-email/resend").json()["sent"] is False


def test_new_passwords_need_eight_characters():
    _, r = _register(TestClient(app), password="seven77")
    assert r.status_code == 422


# --- Google ---

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CLIENT_ID = "test-client.apps.googleusercontent.com"


@pytest.fixture()
def google(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(
        google_auth,
        "_keys",
        lambda: SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=KEY.public_key())),
    )

    def credential(email, sub=None, **over):
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": sub or f"g-{email}",
            "email": email,
            "email_verified": True,
            "name": "Gita G",
            "exp": int(time.time()) + 600,
            **over,
        }
        return jwt.encode(claims, KEY, algorithm="RS256")

    return credential


def test_google_sign_up_then_sign_in(google):
    c = TestClient(app)
    email = f"g{os.urandom(4).hex()}@gmail.com"
    first = c.post("/api/auth/google", json={"credential": google(email)}).json()
    assert first == {"signup": {"email": email, "name": "Gita G"}}  # asks for a business name
    made = c.post("/api/auth/google", json={"credential": google(email), "business_name": "Gita Traders"}).json()
    assert made["user"]["email_verified"] is True
    again = c.post("/api/auth/google", json={"credential": google(email)}).json()
    assert again["user"]["id"] == made["user"]["id"]
    me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {again['access_token']}"}).json()
    assert me["business"]["name"] == "Gita Traders" and me["role"] == "owner"


def test_google_links_an_existing_account(google, outbox):
    c = TestClient(app)
    email, r = _register(c)
    signed_in = c.post("/api/auth/google", json={"credential": google(email)}).json()
    assert signed_in["user"]["id"] == r.json()["user"]["id"]
    # Once linked, another Google account with that address can't take it over.
    assert c.post("/api/auth/google", json={"credential": google(email, sub="someone-else")}).status_code == 409
    _login(email, "secret123")  # the password keeps working too


def test_google_rejects_bad_tokens(google):
    c = TestClient(app)
    email = f"g{os.urandom(4).hex()}@gmail.com"
    for cred, status in (
        (google(email, aud="another-app"), 401),
        (google(email, iss="https://evil.example"), 401),
        (google(email, exp=int(time.time()) - 10), 401),
        (google(email, email_verified=False), 400),
        (google(email)[:-4] + "AAAA", 401),
    ):
        assert c.post("/api/auth/google", json={"credential": cred, "business_name": "X"}).status_code == status


def test_options():
    opts = TestClient(app).get("/api/auth/options").json()
    assert opts["password_min"] == 8 and "google_client_id" in opts and "email" in opts
    assert opts["demo"] is False  # the test database has no demo login, so the page must not advertise one
