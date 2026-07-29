"""facts.py branches not covered by the fixture tests (empty editions, unknown
jerseys, rider careers), on an in-memory DB."""

import duckdb
import pytest

from tour_historian import facts


@pytest.fixture
def mem():
    c = duckdb.connect(":memory:")
    c.execute("""CREATE TABLE riders(row_id VARCHAR, gender VARCHAR, year INTEGER,
                   rank INTEGER, rider VARCHAR, team VARCHAR, total_seconds BIGINT,
                   gap_seconds BIGINT, distance_km DOUBLE, num_stages INTEGER,
                   result_type VARCHAR, is_finisher BOOLEAN)""")
    c.execute("""CREATE TABLE stages(row_id VARCHAR, gender VARCHAR, year INTEGER,
                   stage VARCHAR, yellow_jersey VARCHAR, green_jersey VARCHAR,
                   polka_jersey VARCHAR, white_jersey VARCHAR)""")
    c.execute("INSERT INTO riders VALUES "
              "('r1','M',1989,1,'GREG LEMOND','ADR',100,0,3285,21,'time',true),"
              "('r2','M',1989,2,'LAURENT FIGNON','SUPER U',108,8,3285,21,'time',true),"
              "('r3','M',1990,1,'GREG LEMOND','Z',200,0,3504,21,'time',true),"
              "('r4','M',1991,80,'GREG LEMOND','Z',300,500,NULL,NULL,'time',false)")
    c.execute("INSERT INTO stages VALUES "
              "('s1','M',1989,'21','GREG LEMOND',NULL,NULL,NULL),"
              "('s2','M',1989,'2','LAURENT FIGNON',NULL,NULL,NULL)")
    yield c
    c.close()


def test_winner_none_for_missing_edition(mem):
    assert facts.winner(mem, 1900, "M") is None
    assert facts.gc_standings(mem, 1900, "M") == []


def test_winning_margin_none_without_a_runner_up(mem):
    assert facts.winning_margin_seconds(mem, 1990, "M") is None


def test_jersey_holder_unknown_jersey_is_none(mem):
    assert facts.jersey_holder(mem, 1989, "rainbow", "M") is None


def test_jersey_holder_uses_the_highest_numbered_stage(mem):
    assert facts.jersey_holder(mem, 1989, "YELLOW", "M") == "GREG LEMOND"


def test_jersey_holder_none_when_no_stage_rows(mem):
    assert facts.jersey_holder(mem, 1990, "yellow", "M") is None


def test_rider_career_aggregates_and_is_case_insensitive(mem):
    career = facts.rider_career(mem, "greg lemond")
    assert career.editions == 3 and career.wins == 2
    assert (career.first_year, career.last_year) == (1989, 1991)
    assert career.best_rank == 1


def test_rider_career_unknown_rider_is_none(mem):
    assert facts.rider_career(mem, "nobody") is None


def test_edition_summary_of_a_missing_edition(mem):
    s = facts.edition_summary(mem, 1900, "M")
    assert s["winner"] is None and s["podium"] == []
    assert s["distance_km"] is None and s["num_stages"] is None
    assert set(s["jerseys"]) == set(facts.JERSEY_COLUMNS)


def test_edition_fields_omit_missing_figures(mem):
    fields = facts.edition_fields(facts.edition_summary(mem, 1991, "M"))
    assert set(fields) == {"e1991M.year"}
    assert fields["e1991M.year"].role == "edition_year"


def test_to_fields_prefixes_names():
    fields = facts.to_fields("e1989M", {"margin_seconds": (8, "seconds", "winning_margin")})
    assert fields["e1989M.margin_seconds"] == facts.Field(8, "seconds", "winning_margin")
