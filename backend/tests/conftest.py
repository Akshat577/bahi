import os
import tempfile

# Must run before anything imports the app: the engine is created from DATABASE_URL at import time.
# (conftest.py loads before every test module, so this is the one safe place.)
# Set TEST_DATABASE_URL to run the suite against PostgreSQL (use an empty, throwaway database).
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["RATE_LIMITS"] = "off"  # tests register many users from one address; test_security turns limits on

import pytest

from app.services import ai, gstin_lookup, mail


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call Gemini, even when a key is configured. Tests that exercise AI stub it themselves."""
    monkeypatch.setattr(ai, "available", lambda: False)
    monkeypatch.setattr(gstin_lookup, "GSTIN_API_KEY", "")  # and never spend real GSTIN lookup credits
    monkeypatch.setattr(mail, "BREVO_API_KEY", "")  # and never email the made-up test addresses
