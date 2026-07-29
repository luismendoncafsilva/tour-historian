"""The API surfaces typed failures instead of an opaque 500."""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tour_historian import app as appmod  # noqa: E402
from tour_historian.errors import DatabaseNotBuiltError, LLMError  # noqa: E402

client = TestClient(appmod.app, raise_server_exceptions=False)


def test_empty_question_is_rejected():
    r = client.post("/ask", json={"question": "   "})
    assert r.status_code == 422


def test_setup_error_is_500_with_detail(monkeypatch):
    monkeypatch.setattr(appmod, "answer",
                        lambda q: (_ for _ in ()).throw(DatabaseNotBuiltError("run make build")))
    r = client.post("/ask", json={"question": "who won in 1989?"})
    assert r.status_code == 500
    assert r.json() == {"error": "DatabaseNotBuiltError", "detail": "run make build"}


def test_llm_error_is_503(monkeypatch):
    monkeypatch.setattr(appmod, "answer",
                        lambda q: (_ for _ in ()).throw(LLMError("upstream down")))
    r = client.post("/ask", json={"question": "who won in 1989?"})
    assert r.status_code == 503
    assert r.json()["error"] == "LLMError"


def test_unexpected_error_is_generic_500(monkeypatch):
    monkeypatch.setattr(appmod, "answer",
                        lambda q: (_ for _ in ()).throw(RuntimeError("boom")))
    r = client.post("/ask", json={"question": "who won in 1989?"})
    assert r.status_code == 500
    assert "boom" not in r.text          # internals stay in the logs
