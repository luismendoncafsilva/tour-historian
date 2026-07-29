"""FastAPI service (app.py). The orchestrator is stubbed — no LLM calls."""

import pytest

from tour_historian import app as appmod
from tour_historian.answer import Answer

fastapi_testclient = pytest.importorskip("fastapi.testclient")


@pytest.fixture
def client():
    return fastapi_testclient.TestClient(appmod.app)


def test_ask_returns_the_full_answer_shape(monkeypatch, client):
    monkeypatch.setattr(appmod, "answer", lambda q: Answer(
        f"answer to {q}", "sql", citations=["r1"], caveat="c", why="w", sql="SELECT 1"))
    body = client.post("/ask", json={"question": "who won in 1989?"}).json()
    assert body == {"text": "answer to who won in 1989?", "route": "sql",
                    "refused": False, "citations": ["r1"], "caveat": "c",
                    "why": "w", "sql": "SELECT 1"}


def test_ask_surfaces_refusals(monkeypatch, client):
    monkeypatch.setattr(appmod, "answer",
                        lambda q: Answer("nope", "refuse", refused=True, why="causal"))
    body = client.post("/ask", json={"question": "why?"}).json()
    assert (body["refused"], body["route"], body["why"]) == (True, "refuse", "causal")


def test_ask_requires_a_question(client):
    assert client.post("/ask", json={}).status_code == 422


def test_home_serves_the_chat_ui(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "<html" in resp.text.lower()
