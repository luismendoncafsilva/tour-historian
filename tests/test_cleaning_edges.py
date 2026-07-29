"""Remaining cleaning-rule edge cases (blank/None inputs, null literals)."""

from tour_historian import cleaning as c


def test_normalize_team_none_and_blank():
    assert c.normalize_team(None) is None
    assert c.normalize_team("   ") is None


def test_split_winner_blank_cell():
    assert c.split_winner("   ") == (None, None)


def test_split_winner_team_only_cell_has_no_rider():
    assert c.split_winner("(Some Team)") == (None, "Some Team")


def test_split_winner_unparenthesized_cell_is_all_rider():
    assert c.split_winner("  Greg LeMond ") == ("Greg LeMond", None)


def test_clean_jersey_null_literals():
    for literal in ("Nan", "NONE", "null", "N/A", "na", "-", " "):
        assert c.clean_jersey(literal) is None


def test_known_errors_inventory_covers_r1_to_r5():
    assert [e["id"] for e in c.KNOWN_ERRORS] == ["R1", "R2", "R3", "R4", "R5"]
    assert {e["class"] for e in c.KNOWN_ERRORS} == {"patch", "exclude", "surface"}


def test_stable_row_id_treats_none_as_empty():
    assert c.stable_row_id(None, 1) == c.stable_row_id("", 1)
