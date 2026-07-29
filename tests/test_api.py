"""API surface: the unauthenticated /ask endpoint must bound input and throttle
callers (each question spends paid LLM calls)."""

import pytest
from fastapi.testclient import TestClient

from tour_historian import app as appmod
from tour_historian.answer import Answer


def _stub(question: str) -> Answer:
    return Answer(text=f"ok: {question}", route="sql")


@pytest.fixture()
def client(monkeypatch):
    appmod._hits.clear()
    monkeypatch.setattr(appmod, "answer", _stub)
    return TestClient(appmod.app)


def test_rejects_overlong_question(client):
    r = client.post("/ask", json={"question": "x" * (appmod.MAX_QUESTION_CHARS + 1)})
    assert r.status_code == 422


def test_rejects_blank_question(client):
    assert client.post("/ask", json={"question": "   "}).status_code == 422


def test_rate_limited(client):
    for _ in range(appmod.RATE_LIMIT_REQUESTS):
        assert client.post("/ask", json={"question": "who won 1989"}).status_code == 200
    assert client.post("/ask", json={"question": "who won 1989"}).status_code == 429


def test_upstream_failure_still_counts_against_the_limit(monkeypatch):
    """A failing question is a spent LLM call, so the error route must not be a
    free bypass of the throttle."""
    appmod._hits.clear()
    monkeypatch.setattr(appmod, "answer",
                        lambda _q: (_ for _ in ()).throw(RuntimeError("upstream")))
    client = TestClient(appmod.app)
    for _ in range(appmod.RATE_LIMIT_REQUESTS):
        assert client.post("/ask", json={"question": "q"}).json()["route"] == "error"
    assert client.post("/ask", json={"question": "q"}).status_code == 429
