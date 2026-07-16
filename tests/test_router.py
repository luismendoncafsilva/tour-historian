"""Routing smoke + the A2 adversarial case (live; skipped without an API key)."""

import pytest

from conftest import has_api_key

pytestmark = pytest.mark.skipif(not has_api_key(), reason="needs ANTHROPIC_API_KEY")


@pytest.mark.parametrize("question,expected", [
    ("What was the smallest winning margin ever?", "sql"),
    ("How many stages did Merckx win?", "sql"),
    ("Tell me the story of the 1989 race", "rag"),
])
def test_router_routes(question, expected):
    from tour_historian.router import route
    assert route(question).route == expected


def test_factual_routed_to_rag_would_be_caught_by_grounding():
    # A2 residual: even if a factual question is misrouted to rag, the field-bound
    # groundedness gate blocks an ungrounded number. Verified in test_guardrails;
    # here we assert the router does NOT send a clear aggregate to rag.
    from tour_historian.router import route
    assert route("smallest winning margin in Tour history?").route == "sql"
