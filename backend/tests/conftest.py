import os
import tempfile

# Must run before anything imports the app: the engine is created from DATABASE_URL at import time.
# (conftest.py loads before every test module, so this is the one safe place.)
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest

from app.services import ai, gstin_lookup


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call Gemini, even when a key is configured. Tests that exercise AI stub it themselves."""
    monkeypatch.setattr(ai, "available", lambda: False)
    monkeypatch.setattr(gstin_lookup, "GSTIN_API_KEY", "")  # and never spend real GSTIN lookup credits
