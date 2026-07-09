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


# ---- regressions from the multi-stage expansion (found by the tune eval) ---- #
def test_gc_win_defers_not_checked_against_stage_winner(stage):
    """'won the GC' is a different fact than 'won the stage' -- must defer, not misfire."""
    v = check_sentence("Tadej Pogačar won the overall general classification.", stage)
    assert v is None  # stage_winner fact is Pogačar here too, but must not be how we got there


def test_km_fragment_does_not_match_total_distance():
    """'10 km remaining' / 'final 3 km' describe a FRAGMENT, not the stage's total length."""
    itt = load_stage("tdf2024-s21")  # distance_km = 33.7
    v = check_sentence("Evenepoel attacked Pogačar with 10 km remaining to seize the stage win.", itt)
    assert v is None

    mountain = load_stage("tdf2025-s12")  # distance_km = 180.6
    v2 = check_sentence(
        "Attacking inside the final 3 km of a summit finish let Pogačar's gap hold to the line.",
        mountain,
    )
    assert v2 is None


def test_km_named_rule_reference_is_not_a_distance_claim():
    """'the 3-kilometre rule' is a named cycling rule, not a stage-distance claim."""
    crash_stage = load_stage("tdf2024-s01")  # distance_km = 206.0
    v = check_sentence(
        "Thanks to the 3-kilometre rule, the affected riders lost no overall time.",
        crash_stage,
    )
    assert v is None


def test_interpretive_hedge_defers_even_with_matching_number(stage):
    """A sentence that restates a number AND draws a conclusion must defer to the judge,
    not let the bare numeric match decide the whole sentence's verdict."""
    v = check_sentence(
        "An 18-second gap and a 90-second overall lead suggest Pogačar's advantage is not "
        "yet completely secure with mountains still to come.",
        load_stage("tdf2025-s12"),
    )
    assert v is None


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
