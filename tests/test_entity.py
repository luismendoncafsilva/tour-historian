"""Entity resolution: aliases/accents resolve; below-threshold refuses."""

from tour_historian.entity import fold, resolve


def test_fold_strips_accents_and_case():
    assert fold("Pogačar") == "pogacar"
    assert fold("  GREG LEMOND ") == "greg lemond"


def test_accent_insensitive_match(conn):
    r = resolve("pogacar")
    assert r.resolved and "POGA" in r.match.upper()


def test_nickname_alias(conn):
    r = resolve("the Badger")
    assert r.resolved and "HINAULT" in r.match.upper()


def test_below_threshold_refuses_rather_than_mismaps(conn):
    r = resolve("zzzzzzzz qwerty not a rider", threshold=0.95)
    assert not r.resolved and r.match is None
