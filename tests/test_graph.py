"""T4 verification: agent graph control flow (all model calls stubbed, no API).

The three failure modes from the eng review, each pinned by a test:
- happy path finalizes grounded;
- a KB-starved / unsupported draft never loops forever (cap + flag-and-ship);
- critic-off (baseline) never rewrites.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from tdf_analyst.graph import run_pipeline  # noqa: E402
from tdf_analyst.judge import Judge  # noqa: E402
from tdf_analyst.retrieval import KBRetriever  # noqa: E402
from tdf_analyst.tracing import tracing_enabled  # noqa: E402

GROUNDED = json.dumps({"label": "reasonable_inference", "cited_fact_id": "f_attack",
                       "rationale": "stub grounded"})
SPECULATIVE = json.dumps({"label": "speculative", "cited_fact_id": None,
                          "rationale": "stub speculative"})


@pytest.fixture(scope="module")
def retriever():
    return KBRetriever()


class CountingWriter:
    """Stub writer that records how many times it was called."""

    def __init__(self, drafts: list[str]):
        self.drafts = drafts
        self.calls = 0

    def __call__(self, system: str, user: str) -> str:
        draft = self.drafts[min(self.calls, len(self.drafts) - 1)]
        self.calls += 1
        return draft


def test_happy_path_finalizes_grounded(retriever):
    writer = CountingWriter(["The attack on Pla d'Adet decided the stage."])
    judge = Judge(call_fn=lambda s, u: GROUNDED, use_cache=False)
    result = run_pipeline("tdf2024-s14", judge=judge, writer_call_fn=writer,
                          retriever=retriever, use_cache=False)
    assert writer.calls == 1
    assert result.grounding_pass_rate == 1.0
    assert not result.low_confidence
    assert result.rewrite_rounds == 0


def test_unsupported_draft_triggers_capped_rewrite_then_flags(retriever):
    """A draft the judge always rejects must stop at the cap and ship flagged."""
    writer = CountingWriter(["Vingegaard was secretly ill."])  # never improves
    judge = Judge(call_fn=lambda s, u: SPECULATIVE, use_cache=False)
    result = run_pipeline("tdf2024-s14", judge=judge, writer_call_fn=writer,
                          retriever=retriever, use_cache=False, max_rewrites=2)
    assert writer.calls == 3            # initial write + 2 rewrites, then STOP
    assert result.rewrite_rounds == 2
    assert result.low_confidence        # flag-and-ship, not a hang or a lie
    assert result.flagged               # unsupported sentences visible, not dropped


def test_rewrite_can_recover(retriever):
    """Second draft fixes the claim -> grounded, no flag."""
    writer = CountingWriter([
        "Vingegaard was secretly ill.",                    # rejected
        "The attack on Pla d'Adet decided the stage.",     # accepted
    ])
    calls = {"n": 0}

    def judge_fn(system: str, user: str) -> str:
        calls["n"] += 1
        return SPECULATIVE if "secretly ill" in user else GROUNDED

    judge = Judge(call_fn=judge_fn, use_cache=False)
    result = run_pipeline("tdf2024-s14", judge=judge, writer_call_fn=writer,
                          retriever=retriever, use_cache=False)
    assert writer.calls == 2
    assert result.rewrite_rounds == 1
    assert result.grounding_pass_rate == 1.0
    assert not result.low_confidence


def test_critic_off_never_rewrites(retriever):
    """Baseline arm (T6): write once, score once, ship as-is without flags-as-low-conf."""
    writer = CountingWriter(["Vingegaard was secretly ill."])
    judge = Judge(call_fn=lambda s, u: SPECULATIVE, use_cache=False)
    result = run_pipeline("tdf2024-s14", critic_enabled=False, judge=judge,
                          writer_call_fn=writer, retriever=retriever, use_cache=False)
    assert writer.calls == 1
    assert result.critic_enabled is False
    assert result.grounding_pass_rate == 0.0   # scored, so the baseline delta exists
    assert not result.low_confidence           # baseline isn't "flagged", it's the control


def test_tracing_noop_without_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    # module already imported with no keys in test env -> must be a no-op
    assert tracing_enabled() is False
