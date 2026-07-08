"""T2 verification: deterministic rules + verify pipeline (no API — judge is stubbed)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from tdf_analyst.data import load_stage  # noqa: E402
from tdf_analyst.deterministic import check_sentence  # noqa: E402
from tdf_analyst.judge import Judge  # noqa: E402
from tdf_analyst.schemas import ClaimLabel  # noqa: E402
from tdf_analyst.verify import split_sentences, verify_analysis  # noqa: E402


@pytest.fixture()
def stage():
    return load_stage("tdf2024-s14")


# ------------------------- deterministic rules ------------------------- #
def test_winner_supported(stage):
    v = check_sentence("Tadej Pogačar won stage 14.", stage)
    assert v is not None
    assert v.label == ClaimLabel.DIRECTLY_SUPPORTED
    assert v.fact.id == "f_winner"


def test_winner_contradicted(stage):
    v = check_sentence("Jonas Vingegaard won stage 14 ahead of Pogačar.", stage)
    assert v is not None
    assert v.label == ClaimLabel.CONTRADICTED
    assert v.fact.id == "f_winner"


def test_winner_accent_insensitive(stage):
    v = check_sentence("Tadej Pogacar won the stage.", stage)  # no accent
    assert v is not None and v.label == ClaimLabel.DIRECTLY_SUPPORTED


def test_margin_supported(stage):
    v = check_sentence("Pogačar's winning margin over the next rider was 39 seconds.", stage)
    assert v is not None
    assert v.label == ClaimLabel.DIRECTLY_SUPPORTED
    assert v.fact.key == "winning_margin_over_second_s"


def test_margin_contradicted(stage):
    v = check_sentence("His winning margin was 55 seconds.", stage)
    assert v is not None and v.label == ClaimLabel.CONTRADICTED


def test_distance_supported(stage):
    v = check_sentence("The stage covered 151.9 km through the Pyrenees.", stage)
    assert v is not None and v.fact.key == "distance_km"
    assert v.label == ClaimLabel.DIRECTLY_SUPPORTED


def test_interpretive_sentence_defers_to_judge(stage):
    # No rule should fire on a tactical read — that's the judge's job.
    v = check_sentence("Catching the breakaway set up a straight fight among the favourites.", stage)
    assert v is None


def test_no_rider_no_verdict(stage):
    assert check_sentence("The crowd's favourite won everyone's hearts.", stage) is None


# ------------------------------ judge glue ----------------------------- #
def _stub_judge(label: str, fact_id: str | None, use_cache=False) -> Judge:
    payload = json.dumps({"label": label, "cited_fact_id": fact_id, "rationale": "stub"})
    return Judge(call_fn=lambda system, user: payload, use_cache=use_cache)


def test_judge_downgrades_uncited_grounded_label(stage):
    """A 'grounded' verdict citing no real fact must be downgraded to speculative."""
    judge = _stub_judge("reasonable_inference", None)
    result = judge.judge_sentence("Some tactical read.", stage)
    assert result.label == ClaimLabel.SPECULATIVE


def test_judge_downgrades_phantom_citation(stage):
    judge = _stub_judge("directly_supported", "f_does_not_exist")
    result = judge.judge_sentence("Some claim.", stage)
    assert result.label == ClaimLabel.SPECULATIVE


def test_judge_accepts_valid_citation(stage):
    judge = _stub_judge("reasonable_inference", "f_attack")
    result = judge.judge_sentence("The attack decided the stage.", stage)
    assert result.label == ClaimLabel.REASONABLE_INFERENCE
    assert result.cited_fact_id == "f_attack"


# --------------------------- verify_analysis --------------------------- #
def test_split_sentences():
    text = "Pogačar won. The margin was 39 seconds! Was the break ever safe? No."
    assert len(split_sentences(text)) == 4


def test_verify_analysis_mixes_rules_and_judge(stage):
    judge = _stub_judge("speculative", None)
    text = ("Tadej Pogačar won stage 14. "
            "Vingegaard was secretly ill that morning.")
    result = verify_analysis(text, stage, judge=judge)
    assert len(result.verdicts) == 2
    # sentence 1: deterministic rule; sentence 2: stubbed judge -> speculative
    assert result.verdicts[0].label == ClaimLabel.DIRECTLY_SUPPORTED
    assert result.verdicts[1].label == ClaimLabel.SPECULATIVE
    assert result.grounding_pass_rate == 0.5
    assert result.flagged[0].index == 1


def test_bland_detection(stage):
    """All directly_supported + zero inference == bland (premise #5 made testable)."""
    judge = _stub_judge("directly_supported", "f_winner")
    text = ("Tadej Pogačar won stage 14. "
            "Pogačar's winning margin over the next rider was 39 seconds.")
    result = verify_analysis(text, stage, judge=judge)
    assert result.grounding_pass_rate == 1.0
    assert result.insight_score == 0.0
    assert result.is_bland
