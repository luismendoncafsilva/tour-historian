"""Explicit, typed router (single-shot, Decision A2).

Emits sql | rag | clarify | refuse. Causal/out-of-scope refusals are decided
deterministically by guardrails.check_answerable BEFORE the LLM router runs;
the router only separates factual (sql) from narrative (rag) from ambiguous
(clarify). Routing accuracy is measured on its own in evals.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Literal

from .config import load_config
from .errors import LLMError

logger = logging.getLogger(__name__)

Route = Literal["sql", "rag", "clarify", "refuse"]
_ROUTES = ("sql", "rag", "clarify", "refuse")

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
    client = anthropic.Anthropic(api_key=cfg.require_anthropic_api_key())
    try:
        msg = client.messages.create(
            model=cfg.models.llm_router, max_tokens=120,
            system=_SYSTEM, messages=[{"role": "user", "content": question}],
        )
    except anthropic.AnthropicError as e:
        raise LLMError(f"router call failed: {type(e).__name__}: {e}") from e

    from .llm import strip_fences, text_of
    text = strip_fences(text_of(msg))
    # A malformed route degrades to "clarify" (asking the user beats guessing a tool),
    # but it is logged — a silent fallback here would hide a broken router.
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("router returned non-JSON output: %r", text)
        return RouteDecision("clarify", "router returned unparseable output")
    if not isinstance(data, dict):
        logger.warning("router returned JSON %s, expected an object: %r",
                       type(data).__name__, text)
        return RouteDecision("clarify", "router returned unparseable output")
    r = data.get("route")
    if r not in _ROUTES:
        logger.warning("router returned unknown route %r", r)
        return RouteDecision("clarify", f"router returned unknown route: {r!r}")
    return RouteDecision(r, str(data.get("reason", "")))
