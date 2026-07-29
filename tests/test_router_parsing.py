"""Router output parsing (offline: the Anthropic client is faked)."""

import pytest
from fakes import install_fake_anthropic

from tour_historian import router


def _route(monkeypatch, reply: str):
    calls = install_fake_anthropic(monkeypatch, [reply])
    return router.route("who won in 1989?"), calls


@pytest.mark.parametrize("route", ["sql", "rag", "clarify", "refuse"])
def test_valid_routes_parsed(monkeypatch, route):
    decision, _ = _route(monkeypatch, f'{{"route": "{route}", "reason": "r"}}')
    assert (decision.route, decision.reason) == (route, "r")


def test_fenced_json_is_parsed(monkeypatch):
    decision, _ = _route(monkeypatch, '```json\n{"route": "rag", "reason": "story"}\n```')
    assert decision.route == "rag"


def test_unknown_route_falls_back_to_clarify(monkeypatch):
    decision, _ = _route(monkeypatch, '{"route": "sqlish", "reason": "r"}')
    assert decision.route == "clarify"


def test_missing_route_key_falls_back_to_clarify(monkeypatch):
    decision, _ = _route(monkeypatch, '{"reason": "r"}')
    assert (decision.route, decision.reason) == ("clarify", "r")


def test_unparseable_output_falls_back_to_clarify(monkeypatch):
    decision, _ = _route(monkeypatch, "I think this is a SQL question")
    assert decision.route == "clarify"
    assert "unparseable" in decision.reason


def test_non_object_json_falls_back_to_clarify(monkeypatch):
    # json.loads succeeds but the result has no .get -> AttributeError branch.
    decision, _ = _route(monkeypatch, '["sql"]')
    assert decision.route == "clarify"


def test_question_and_router_model_are_sent(monkeypatch):
    _, calls = _route(monkeypatch, '{"route": "sql", "reason": ""}')
    assert calls[0]["messages"] == [{"role": "user", "content": "who won in 1989?"}]
    assert calls[0]["system"] is router._SYSTEM
