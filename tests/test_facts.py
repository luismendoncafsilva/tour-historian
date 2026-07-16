"""Hand-verified edition fixtures — the trust anchor for the facts module."""

from tour_historian import facts


def test_1989_is_the_eight_second_tour(conn):
    assert facts.winning_margin_seconds(conn, 1989, "M") == 8
    w = facts.winner(conn, 1989, "M")
    assert w.rider == "GREG LEMOND" and w.rank == 1


def test_1989_podium_order(conn):
    podium = facts.gc_standings(conn, 1989, "M", top=3)
    assert [r.rider for r in podium] == ["GREG LEMOND", "LAURENT FIGNON", "PEDRO DELGADO"]


def test_first_tour_winner_1903(conn):
    assert facts.winner(conn, 1903, "M").rider == "MAURICE GARIN"


def test_women_edition_present(conn):
    w = facts.winner(conn, 2022, "W")
    assert w is not None and w.rider == "ANNEMIEK VAN VLEUTEN"


def test_jersey_before_introduction_is_refused(conn):
    # green jersey introduced 1953 -> None (answer layer refuses) for 1930
    assert facts.jersey_holder(conn, 1930, "green", "M") is None
    # yellow always available
    assert facts.jersey_holder(conn, 2024, "yellow", "M") is not None


def test_edition_fields_have_units_and_roles(conn):
    fields = facts.edition_fields(facts.edition_summary(conn, 1989, "M"))
    margin = fields["e1989M.margin_seconds"]
    assert margin.value == 8 and margin.unit == "seconds" and margin.role == "winning_margin"
