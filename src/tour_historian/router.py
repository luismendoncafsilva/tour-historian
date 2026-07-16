"""Explicit, typed router (single-shot, Decision A2).

Emits sql | rag | clarify | refuse. Causal/out-of-scope refusals are decided
deterministically by guardrails.check_answerable BEFORE the LLM router runs;
the router only separates factual (sql) from narrative (rag) from ambiguous
(clarify). Routing accuracy is measured on its own in evals.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from .config import load_config

Route = Literal["sql", "rag", "clarify", "refuse"]

_SYSTEM = """You route Tour de France questions to one tool. Output STRICT JSON:
{"route": "sql|rag|clarify|refuse", "reason": "<short>"}.

- "sql": factual / aggregate / superlative / lookups with a definite answer
  (winners, margins, counts, rankings, "who won", "how many", "smallest/most").
- "rag": narrative recap or fuzzy discovery
  ("tell me the story of", "what happened in", "editions like", "riders similar to").
- "clarify": genuinely under-specified (e.g. "who won the Tour?" with no year, or a
  bare "who won in 2023?" where men vs women changes the answer).
- "refuse": the question is NOT about Tour de France results/standings/stages at all
  (e.g. "capital of France", other sports, general trivia). Out of scope.

The data has GC final standings and stage results only. Default gender is men unless
the question says women/female. Do NOT clarify when a specific rider, team, year, or
superlative is named — those are answerable, prefer "sql". Output ONLY the JSON."""


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str


def route(question: str) -> RouteDecision:
    import anthropic

    cfg = load_config()
    client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)
    msg = client.messages.create(
        model=cfg.models.llm_router, max_tokens=120,
        system=_SYSTEM, messages=[{"role": "user", "content": question}],
    )
    from .llm import strip_fences, text_of
    text = strip_fences(text_of(msg))
    try:
        data = json.loads(text)
        r = data.get("route", "clarify")
        if r not in ("sql", "rag", "clarify", "refuse"):
            r = "clarify"
        return RouteDecision(r, data.get("reason", ""))
    except (json.JSONDecodeError, AttributeError):
        return RouteDecision("clarify", "router returned unparseable output")
