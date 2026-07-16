"""One regression fixture per known scrape error (Rule R1-R5)."""

from tour_historian.cleaning import (
    classify_result_type,
    clean_jersey,
    is_finisher,
    normalize_team,
    split_winner,
    stable_row_id,
)


def test_r1_placeholder_team_becomes_none():
    assert normalize_team("TDF 1903 ***") is None
    assert normalize_team("(Tdf 1905 ***)") is None
    assert normalize_team("MOVISTAR TEAM WOMEN") == "MOVISTAR TEAM WOMEN"
    assert normalize_team("") is None


def test_r2_garbage_result_type_is_malformed():
    assert classify_result_type("time") == "time"
    assert classify_result_type("points") == "points"
    assert classify_result_type("no-results") == "no-results"
    assert classify_result_type("21") == "malformed"
    assert classify_result_type(None) == "malformed"


def test_r3_no_results_is_not_a_finisher():
    assert is_finisher("no-results", 0) is False
    assert is_finisher("time", 0) is False       # zero seconds is not a real finish
    assert is_finisher("time", 340394) is True


def test_r4_split_winner_from_team():
    rider, team = split_winner("Romain Bardet  (Team Dsm-Firmenich Postnl)")
    assert rider == "Romain Bardet"
    assert team == "Team Dsm-Firmenich Postnl"
    assert split_winner("Maurice Garin  (Tdf 1903 ***)") == ("Maurice Garin", None)
    assert split_winner(None) == (None, None)


def test_r5_empty_jersey_is_none():
    assert clean_jersey("") is None
    assert clean_jersey(None) is None
    assert clean_jersey("Lorena Wiebes") == "Lorena Wiebes"


def test_stable_row_id_is_deterministic_and_order_independent():
    a = stable_row_id("M", 1989, "GREG LEMOND", 1)
    b = stable_row_id("M", 1989, "greg lemond", 1)   # case-folded
    assert a == b and len(a) == 16
    assert stable_row_id("M", 1989, "X", 1) != stable_row_id("M", 1989, "X", 2)
