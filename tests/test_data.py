"""T1 verification: the stage fixture and gold set load and are internally consistent."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tdf_analyst.data import gold_by_split, load_gold_set, load_stage  # noqa: E402
from tdf_analyst.schemas import ClaimLabel, GROUNDED_LABELS, Split  # noqa: E402

STAGE_ID = "tdf2024-s14"


def test_stage_loads_and_facts_are_keyed():
    stage = load_stage(STAGE_ID)
    assert stage.id == STAGE_ID
    assert stage.facts, "stage must carry facts"
    # deterministic keyed lookup works and resolves an exact fact
    winner = stage.fact("stage_winner")
    assert winner is not None and winner.value == "Tadej Pogačar"
    # every fact points at a real source
    source_ids = {s.id for s in stage.sources}
    for f in stage.facts:
        assert f.source_id in source_ids, f"fact {f.id} cites unknown source {f.source_id}"


def test_authority_resolves_conflicts():
    """A higher-authority source must win when two facts share a key."""
    stage = load_stage(STAGE_ID)
    # synthesize a conflicting low-authority fact for the same key
    from tdf_analyst.schemas import Fact, FactCategory

    stage.facts.append(
        Fact(id="f_bogus", category=FactCategory.RESULT, key="stage_winner",
             value="Someone Else", source_id="s_report")  # authority 1 < official 3
    )
    assert stage.fact("stage_winner").value == "Tadej Pogačar"


def test_gold_set_split_is_disjoint_and_balanced():
    claims = load_gold_set()
    assert len(claims) >= 12, "want a meaningful gold set"

    ids = [c.id for c in claims]
    assert len(ids) == len(set(ids)), "gold claim ids must be unique"

    tune = {c.id for c in gold_by_split(claims, Split.TUNE)}
    holdout = {c.id for c in gold_by_split(claims, Split.HOLDOUT)}
    assert tune and holdout, "both splits must be non-empty"
    assert tune.isdisjoint(holdout), "tune and holdout must not overlap"

    # all four labels are represented (the verifier must handle each)
    labels = {c.expected_label for c in claims}
    assert labels == set(ClaimLabel), f"gold set is missing labels: {set(ClaimLabel) - labels}"


def test_grounded_claims_reference_a_real_fact():
    stage = load_stage(STAGE_ID)
    fact_ids = {f.id for f in stage.facts}
    for c in load_gold_set():
        if c.expected_label in GROUNDED_LABELS and c.source_id:
            assert c.source_id in fact_ids, f"gold claim {c.id} cites unknown fact {c.source_id}"
