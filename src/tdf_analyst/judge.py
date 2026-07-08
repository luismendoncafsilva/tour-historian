"""LLM judge for interpretive claims.

The deterministic rules handle machine-verifiable facts; everything else — tactical
reads, inferences, speculation — is judged by Claude against the 4-label rubric. The
judge sees ONLY the stage's facts (with ids) and the sentence; its output is schema-
constrained JSON. All responses go through the fixture cache, so reruns are free and
deterministic.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable, Optional

from . import cache
from .schemas import ClaimLabel, Stage

if TYPE_CHECKING:  # avoid importing chroma-adjacent module at runtime unless used
    from .retrieval import SourcePacket

DEFAULT_MODEL = "claude-opus-4-8"

RUBRIC = """You are a rigorous fact-checker for cycling race analysis. You will be given
the complete set of KNOWN FACTS about one race stage, and ONE sentence from a generated
analysis. Classify the sentence with exactly one label:

- "directly_supported": the sentence restates or is directly entailed by one of the facts.
- "reasonable_inference": the sentence goes beyond the facts but is a defensible reading
  that FOLLOWS from them (tactical interpretation, GC arithmetic, combining facts). It must
  be anchored in at least one specific fact.
- "speculative": the sentence asserts something the facts neither state nor support
  (motives, health, weather, crowds, unstated team tactics). Plausibility is NOT support.
- "contradicted": the sentence conflicts with one of the facts.

Rules:
- Judge ONLY against the provided facts. Do not use outside knowledge of the race.
- If a sentence is grounded (first two labels), cite the single most relevant fact id.
- Be strict: when torn between reasonable_inference and speculative, ask whether a named
  fact actually does the supporting work. If not, it is speculative."""

_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {
            "type": "string",
            "enum": [label.value for label in ClaimLabel],
        },
        "cited_fact_id": {"type": ["string", "null"]},
        "rationale": {"type": "string"},
    },
    "required": ["label", "cited_fact_id", "rationale"],
    "additionalProperties": False,
}


def _facts_block(stage: Stage) -> str:
    lines = [f"STAGE: {stage.name} ({stage.profile}, {stage.distance_km} km)"]
    lines.append(f"START LIST: {', '.join(stage.start_list)}")
    lines.append("KNOWN FACTS:")
    for f in stage.facts:
        detail = f" — {f.detail}" if f.detail else ""
        lines.append(f"- [{f.id}] {f.key} = {f.value}{detail}")
    return "\n".join(lines)


class JudgeResult:
    def __init__(self, label: ClaimLabel, cited_fact_id: Optional[str], rationale: str):
        self.label = label
        self.cited_fact_id = cited_fact_id
        self.rationale = rationale


class Judge:
    """Schema-constrained LLM judge with a fixture cache.

    `call_fn(system, user) -> str` is injectable so tests run without the API.
    The default transport calls Claude with structured output.
    """

    def __init__(self, model: str = DEFAULT_MODEL,
                 call_fn: Optional[Callable[[str, str], str]] = None,
                 use_cache: bool = True):
        self.model = model
        self._call_fn = call_fn
        self.use_cache = use_cache

    def judge_sentence(self, sentence: str, stage: Stage,
                       packet: "Optional[SourcePacket]" = None) -> JudgeResult:
        """Judge one sentence. With a `packet`, KB chunks are citable context too."""
        if packet is not None:
            from .retrieval import packet_block

            context = packet_block(packet)
            citable = packet.citable_ids()
        else:
            context = _facts_block(stage)
            citable = {f.id for f in stage.facts}

        user = f"{context}\n\nSENTENCE TO CLASSIFY:\n{sentence}"

        raw: Optional[str] = None
        if self.use_cache:
            raw = cache.get(self.model, RUBRIC, user)
        if raw is None:
            raw = (self._call_fn or self._call_api)(RUBRIC, user)
            if self.use_cache:
                cache.put(self.model, RUBRIC, user, raw)

        data = json.loads(raw)
        cited = data.get("cited_fact_id") or None
        # A grounded verdict must cite a source that actually exists; if the judge
        # cites a phantom id, the sentence is NOT traceable -> downgrade.
        label = ClaimLabel(data["label"])
        if cited is not None and cited not in citable:
            cited = None
        if label in (ClaimLabel.DIRECTLY_SUPPORTED, ClaimLabel.REASONABLE_INFERENCE) and cited is None:
            label = ClaimLabel.SPECULATIVE
            data["rationale"] = "Downgraded: grounded label without a valid fact citation. " + data.get("rationale", "")
        return JudgeResult(label, cited, data.get("rationale", ""))

    # ------------------------------------------------------------------ #
    def _call_api(self, system: str, user: str) -> str:
        import anthropic  # imported lazily so tests never need the SDK/key

        client = anthropic.Anthropic()
        response = client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=system,
            thinking={"type": "adaptive"},
            output_config={"format": {"type": "json_schema", "schema": _SCHEMA}},
            messages=[{"role": "user", "content": user}],
        )
        return next(b.text for b in response.content if b.type == "text")
