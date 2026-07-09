"""T9 verification: report renderer (pure function, no API)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tdf_analyst.data import load_stage  # noqa: E402
from tdf_analyst.report import render_report  # noqa: E402
from tdf_analyst.schemas import AnalysisResult, ClaimLabel, SentenceVerdict  # noqa: E402


def _result(labels: list[ClaimLabel], critic: bool, rewrites: int = 0,
            low_conf: bool = False) -> AnalysisResult:
    verdicts = [
        SentenceVerdict(index=i, text=f"Sentence {i}.", label=lab,
                        cited_fact_id="f_winner" if lab in
                        (ClaimLabel.DIRECTLY_SUPPORTED, ClaimLabel.REASONABLE_INFERENCE)
                        else None,
                        rationale="r")
        for i, lab in enumerate(labels)
    ]
    return AnalysisResult(stage_id="tdf2024-s14", critic_enabled=critic,
                          verdicts=verdicts, rewrite_rounds=rewrites,
                          low_confidence=low_conf)


def test_report_contains_delta_and_badges():
    stage = load_stage("tdf2024-s14")
    on = _result([ClaimLabel.DIRECTLY_SUPPORTED, ClaimLabel.REASONABLE_INFERENCE], True, 1)
    off = _result([ClaimLabel.DIRECTLY_SUPPORTED, ClaimLabel.SPECULATIVE], False)
    md = render_report(stage, on, off)
    assert "50% without" in md and "100% with" in md  # the baseline delta
    assert "`FACT`" in md and "`INSIGHT`" in md
    assert "critic OFF (baseline)" in md
    assert "[f_winner]" in md  # sentence citation visible


def test_flagged_sentences_struck_not_hidden():
    stage = load_stage("tdf2024-s14")
    on = _result([ClaimLabel.SPECULATIVE], True, 2, low_conf=True)
    md = render_report(stage, on)
    assert "~~Sentence 0.~~" in md          # visible, struck through
    assert "LOW CONFIDENCE" in md           # banner present
    assert "UNSUPPORTED" in md
