"""Core data model for the AI Cycling Analyst.

Everything downstream (fact store, retrieval, writer, critic, scoring) speaks in these
types. Two ideas are load-bearing:

1. A *fact* always carries the *source* it came from, and sources carry an authority
   rank so conflicts resolve deterministically (official results beat journalism beat
   general KB).
2. Verification happens at whole-sentence granularity using a 4-label taxonomy. Grounding
   and insight are *derived* from those labels (see `AnalysisResult`), so the two metrics
   never live in two places.
"""

from __future__ import annotations

from enum import Enum, IntEnum
from typing import Optional

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class SourceAuthority(IntEnum):
    """Higher wins when two sources disagree about the same fact."""

    GENERAL_KB = 0        # curated tactics / rider knowledge base
    JOURNALISM = 1        # race reports, commentary
    RACE_DATA = 2         # timing/telemetry, race-center data
    OFFICIAL_RESULTS = 3  # the official classification / results sheet


class FactCategory(str, Enum):
    RESULT = "result"     # stage winner, placings, time gaps
    GC = "gc"             # general classification standings
    ROUTE = "route"       # distance, profile, categorized climbs
    EVENT = "event"       # notable in-race events (crash, attack, break formed)
    RIDER = "rider"       # rider attributes / role
    TEAM = "team"         # team tactics / role


class ClaimLabel(str, Enum):
    """The verifier assigns exactly one label to each sentence."""

    DIRECTLY_SUPPORTED = "directly_supported"      # restates / entailed by a fact
    REASONABLE_INFERENCE = "reasonable_inference"  # defensible read beyond the facts (INSIGHT)
    SPECULATIVE = "speculative"                    # not supported by available facts
    CONTRADICTED = "contradicted"                  # conflicts with a fact (worst)


#: Labels that count as "grounded" for the grounding pass rate.
GROUNDED_LABELS = frozenset({ClaimLabel.DIRECTLY_SUPPORTED, ClaimLabel.REASONABLE_INFERENCE})


# --------------------------------------------------------------------------- #
# Sources & facts
# --------------------------------------------------------------------------- #
class SourceRef(BaseModel):
    id: str
    name: str
    authority: SourceAuthority
    url: Optional[str] = None
    note: Optional[str] = None


class Fact(BaseModel):
    """A single, citable unit of ground truth about a stage.

    `key` is a stable machine name (e.g. "stage_winner", "gc_leader_gap_s") so the
    deterministic fact store can look it up exactly — no semantic matching on hard facts.
    """

    id: str
    category: FactCategory
    key: str
    value: str
    source_id: str
    detail: Optional[str] = None


class Stage(BaseModel):
    id: str                       # e.g. "tdf2024-s14"
    name: str                     # e.g. "2024 Tour de France — Stage 14"
    date: Optional[str] = None    # ISO date
    distance_km: Optional[float] = None
    profile: Optional[str] = None  # e.g. "high mountain", "flat", "ITT"
    start_list: list[str] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    sources: list[SourceRef] = Field(default_factory=list)

    # -- convenience lookups ------------------------------------------------- #
    def source(self, source_id: str) -> Optional[SourceRef]:
        return next((s for s in self.sources if s.id == source_id), None)

    def fact(self, key: str) -> Optional[Fact]:
        """Deterministic exact lookup, authority-resolved on conflict."""
        matches = [f for f in self.facts if f.key == key]
        if not matches:
            return None
        return max(matches, key=lambda f: self._authority(f))

    def facts_by_category(self, category: FactCategory) -> list[Fact]:
        return [f for f in self.facts if f.category == category]

    def _authority(self, fact: Fact) -> int:
        src = self.source(fact.source_id)
        return int(src.authority) if src else -1


# --------------------------------------------------------------------------- #
# Generation + verification
# --------------------------------------------------------------------------- #
class SentenceVerdict(BaseModel):
    """The critic's judgment of one sentence of a generated analysis."""

    index: int
    text: str
    label: ClaimLabel
    cited_fact_id: Optional[str] = None   # the fact the sentence is grounded in, if any
    rationale: str = ""

    @property
    def is_grounded(self) -> bool:
        return self.label in GROUNDED_LABELS


class AnalysisResult(BaseModel):
    """A generated analysis plus its per-sentence verdicts and derived metrics.

    Grounding and insight are computed here from the verdicts — never stored
    independently — so "the number" has exactly one definition.
    """

    stage_id: str
    critic_enabled: bool = True           # for the critic-off vs critic-on baseline
    verdicts: list[SentenceVerdict] = Field(default_factory=list)
    low_confidence: bool = False          # set when the critic hit its rewrite cap
    rewrite_rounds: int = 0

    @property
    def text(self) -> str:
        return " ".join(v.text for v in self.verdicts)

    @property
    def grounding_pass_rate(self) -> float:
        if not self.verdicts:
            return 0.0
        grounded = sum(1 for v in self.verdicts if v.is_grounded)
        return grounded / len(self.verdicts)

    @property
    def insight_score(self) -> float:
        """Share of *grounded* sentences that are real inferences, not restatement.

        A bland analysis (all `directly_supported`) scores high grounding but ~0 insight
        — which is exactly the failure the two-axis score exists to expose.
        """
        grounded = [v for v in self.verdicts if v.is_grounded]
        if not grounded:
            return 0.0
        inferences = sum(1 for v in grounded if v.label == ClaimLabel.REASONABLE_INFERENCE)
        return inferences / len(grounded)

    @property
    def flagged(self) -> list[SentenceVerdict]:
        """Sentences the reader should distrust: shown, never silently dropped."""
        return [v for v in self.verdicts if not v.is_grounded]

    @property
    def is_bland(self) -> bool:
        """High grounding but no insight — grounded restatement, the thing to avoid."""
        return self.grounding_pass_rate >= 0.8 and self.insight_score == 0.0


# --------------------------------------------------------------------------- #
# Gold set (the eval that validates the critic itself)
# --------------------------------------------------------------------------- #
class Split(str, Enum):
    TUNE = "tune"        # iterate the rubric freely against these
    HOLDOUT = "holdout"  # scored exactly once; the reported number comes from here


class GoldClaim(BaseModel):
    """A hand-labeled sentence used to measure the verifier's own accuracy."""

    id: str
    stage_id: str
    sentence: str
    expected_label: ClaimLabel
    split: Split
    source_id: Optional[str] = None      # the fact/source that grounds it, if grounded
    note: Optional[str] = None
