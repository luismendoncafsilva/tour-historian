"""The sentence-verifier: deterministic rules first, LLM judge for the rest.

verify_sentence() is the core primitive the whole project rests on. verify_analysis()
splits generated prose into sentences and verifies each, producing an AnalysisResult
whose grounding + insight metrics are derived from the verdicts.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Optional

from .deterministic import check_sentence
from .judge import Judge
from .schemas import AnalysisResult, SentenceVerdict, Stage

if TYPE_CHECKING:
    from .retrieval import SourcePacket

# Simple sentence splitter — adequate for analyst prose (no tricky abbreviations).
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text.strip()) if s.strip()]


def verify_sentence(sentence: str, stage: Stage, judge: Optional[Judge] = None,
                    index: int = 0,
                    packet: "Optional[SourcePacket]" = None) -> SentenceVerdict:
    """Deterministic rules first (exact + free); defer everything else to the judge."""
    rule = check_sentence(sentence, stage)
    if rule is not None:
        return SentenceVerdict(index=index, text=sentence, label=rule.label,
                               cited_fact_id=rule.fact.id, rationale=rule.rationale)

    result = (judge or Judge()).judge_sentence(sentence, stage, packet=packet)
    return SentenceVerdict(index=index, text=sentence, label=result.label,
                           cited_fact_id=result.cited_fact_id, rationale=result.rationale)


def verify_analysis(text: str, stage: Stage, judge: Optional[Judge] = None,
                    critic_enabled: bool = True,
                    packet: "Optional[SourcePacket]" = None) -> AnalysisResult:
    judge = judge or Judge()
    verdicts = [
        verify_sentence(sentence, stage, judge=judge, index=i, packet=packet)
        for i, sentence in enumerate(split_sentences(text))
    ]
    return AnalysisResult(stage_id=stage.id, critic_enabled=critic_enabled, verdicts=verdicts)
