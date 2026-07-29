"""/ask reports upstream failures as an `error` route instead of a bare 500."""

import pytest

from tour_historian import app as appmod
from tour_historian.answer import Answer

testclient = pytest.importorskip("fastapi.testclient")


@pytest.fixture
def client():
    return testclient.TestClient(appmod.app)


def test_upstream_failure_is_reported_as_an_error_route(monkeypatch, client):
    def _boom(question):
        raise RuntimeError("Error code: 529 - overloaded_error")

    monkeypatch.setattr(appmod, "answer", _boom)
    resp = client.post("/ask", json={"question": "who won in 1989?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["route"] == "error"
    assert body["refused"] is False          # not a data limitation
    assert "RuntimeError" in body["text"] and "529" in body["text"]
    assert body["why"] == "upstream failure, not a data limitation"


def test_successful_answer_is_passed_through(monkeypatch, client):
    monkeypatch.setattr(appmod, "answer",
                        lambda q: Answer("1989 | 8", "sql", citations=["r1"], sql="SELECT 1"))
    body = client.post("/ask", json={"question": "margin?"}).json()
    assert (body["route"], body["text"], body["citations"]) == ("sql", "1989 | 8", ["r1"])
