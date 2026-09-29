import os
import subprocess
import sys

from fastapi.testclient import TestClient

from app.core import ratelimit
from app.core.config import settings
from app.main import app
from tests.test_api import client  # noqa: F401
from tests.test_bank import _setup


def test_failed_logins_are_limited_per_email(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMITS", "on")
    ratelimit.FAILED_LOGIN.reset()
    c = TestClient(app)
    for _ in range(10):
        assert c.post("/api/auth/login", json={"email": "victim@x.com", "password": "guess"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "victim@x.com", "password": "guess"})
    assert r.status_code == 429 and "Too many failed login attempts" in r.json()["detail"]
    ratelimit.FAILED_LOGIN.reset()


def test_production_refuses_a_weak_or_missing_secret():
    code = "import app.core.config"
    env = {**os.environ, "APP_ENV": "production", "SECRET_KEY": "short"}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=os.getcwd())
    assert r.returncode != 0 and "SECRET_KEY must be set" in r.stderr
    env["SECRET_KEY"] = "x" * 48
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True).returncode == 0


def test_statement_upload_is_capped(client):
    acc, bank, *_ = _setup(client)
    big = b"Date,Narration,Withdrawal Amt.,Deposit Amt.\n" + b"x" * (15 * 1024 * 1024 + 10)
    r = client.post(
        "/api/bank/import", data={"account_id": str(bank["id"])}, files={"file": ("big.csv", big, "text/csv")}
    )
    assert r.status_code == 413


def test_tokens_from_before_a_password_change_are_rejected(client):
    old_token = client.headers["Authorization"]
    new = client.post("/api/auth/password", json={"current_password": "secret123", "new_password": "another123"}).json()
    assert TestClient(app, headers={"Authorization": old_token}).get("/api/parties").status_code == 401
    assert (
        TestClient(app, headers={"Authorization": f"Bearer {new['access_token']}"}).get("/api/parties").status_code
        == 200
    )
