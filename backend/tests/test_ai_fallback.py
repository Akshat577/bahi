import pytest
from google.genai import errors

from app.core.config import settings
from app.shared import ai


class _Resp:
    parsed = {"ok": True}
    text = ""


def _fake(outcomes: dict, calls: list):
    class Models:
        def generate_content(self, model, contents, config):
            calls.append(model)
            code, message = (
                outcomes.get(model, (None, None))
                if isinstance(outcomes.get(model), tuple)
                else (outcomes.get(model), f"{model} says {outcomes.get(model)}")
            )
            if code:
                raise errors.APIError(code, {"error": {"code": code, "message": message}})
            return _Resp()

    class Client:
        models = Models()

    return lambda: Client()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(ai, "_unavailable", set())
    monkeypatch.setattr(settings, "GEMINI_MODELS", ["old", "new", "spare"])
    monkeypatch.setattr(ai, "RETRY_PAUSES", (0, 0, 0))


def test_retired_model_falls_through_and_is_remembered(monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "_client", _fake({"old": 404}, calls))
    assert ai._generate(["x"], dict) == {"ok": True}
    assert ai._generate(["x"], dict) == {"ok": True}
    assert calls == ["old", "new", "new"]  # "old" isn't retried after its 404


def test_busy_models_then_friendly_error(monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "_client", _fake({"old": 503, "new": 429, "spare": 503}, calls))
    with pytest.raises(ai.AIError, match="busy right now"):
        ai._generate(["x"], dict)
    assert calls == ["old", "new", "spare"] * 3  # three rounds before giving up


def test_bad_key_message(monkeypatch):
    monkeypatch.setattr(ai, "_client", _fake({"old": (400, "API key not valid. Please pass a valid API key.")}, []))
    with pytest.raises(ai.AIError, match="API key was rejected"):
        ai._generate(["x"], dict)
