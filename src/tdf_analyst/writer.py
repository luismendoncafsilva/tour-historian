"""The writer: turns a SourcePacket into a tactical analysis.

Two constraints do the grounding work up front (eng-review decision 3 + premise #5):
- ONE claim per sentence, so whole-sentence verification is honest.
- Interpretation over restatement — the analysis must say something a bare results
  sheet doesn't, while staying anchored in the provided sources.

Rewrites receive the critic's flagged sentences as feedback. All calls go through the
fixture cache (deterministic reruns).
"""

from __future__ import annotations

from typing import Callable, Optional

from . import cache
from .retrieval import SourcePacket, packet_block
from .schemas import SentenceVerdict

DEFAULT_MODEL = "claude-opus-4-8"

WRITER_SYSTEM = """You are a professional cycling analyst writing a post-race tactical
analysis of one Tour de France stage. You are given a source packet: authoritative
stage facts and background cycling knowledge.

Hard rules:
- Write 6-10 sentences of flowing prose (no headings, no bullets).
- ONE claim per sentence. Never combine two verifiable statements in one sentence.
- Every sentence must be supportable by the source packet. Do not invent events,
  motives, weather, crowd details, or anything the sources don't support.
- Prefer tactical INTERPRETATION over restatement: explain why the decisive move
  worked, what the time gaps mean for the overall race, how the route shaped the
  outcome. A recap of results without insight is a failure.
- If the sources are thin on some aspect, say less about it rather than speculating."""


def _feedback_block(flagged: list[SentenceVerdict]) -> str:
    lines = ["Your previous draft contained sentences that could NOT be verified against "
             "the sources. Rewrite the full analysis: fix or remove each flagged claim; "
             "keep verified content. Flagged sentences:"]
    for v in flagged:
        lines.append(f'- ({v.label.value}) "{v.text}" — {v.rationale}')
    return "\n".join(lines)


def write_analysis(packet: SourcePacket,
                   flagged: Optional[list[SentenceVerdict]] = None,
                   previous_draft: Optional[str] = None,
                   model: str = DEFAULT_MODEL,
                   call_fn: Optional[Callable[[str, str], str]] = None,
                   use_cache: bool = True) -> str:
    """Write (or rewrite, when `flagged` is given) the stage analysis."""
    parts = [packet_block(packet)]
    if flagged:
        parts.append(f"PREVIOUS DRAFT:\n{previous_draft or ''}")
        parts.append(_feedback_block(flagged))
    else:
        parts.append("Write the tactical analysis of this stage now.")
    user = "\n\n".join(parts)

    raw: Optional[str] = None
    if use_cache:
        raw = cache.get(model, WRITER_SYSTEM, user)
    if raw is None:
        raw = (call_fn or _call_api(model))(WRITER_SYSTEM, user)
        if use_cache:
            cache.put(model, WRITER_SYSTEM, user, raw)
    return raw.strip()


def _call_api(model: str) -> Callable[[str, str], str]:
    def call(system: str, user: str) -> str:
        import anthropic

        client = anthropic.Anthropic()
        response = client.messages.create(
            model=model,
            max_tokens=8000,
            system=system,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": user}],
        )
        return next(b.text for b in response.content if b.type == "text")
    return call
