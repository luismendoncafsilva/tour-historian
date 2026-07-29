"""Deterministic corpus generation (corpus.py)."""

import duckdb
import pytest

from tour_historian import corpus


@pytest.fixture
def mem():
    c = duckdb.connect(":memory:")
    c.execute("""CREATE TABLE riders(row_id VARCHAR, gender VARCHAR, year INTEGER,
                   rank INTEGER, rider VARCHAR, team VARCHAR, total_seconds BIGINT,
                   gap_seconds BIGINT, distance_km DOUBLE, num_stages INTEGER,
                   result_type VARCHAR, is_finisher BOOLEAN)""")
    c.execute("""CREATE TABLE stages(row_id VARCHAR, gender VARCHAR, year INTEGER,
                   stage VARCHAR, start VARCHAR, finish VARCHAR, winner VARCHAR,
                   yellow_jersey VARCHAR, green_jersey VARCHAR, polka_jersey VARCHAR,
                   white_jersey VARCHAR)""")
    rows = [
        ("r1", "M", 1989, 1, "Greg LeMond", "ADR", 100, 0),
        ("r2", "M", 1989, 2, "Laurent Fignon", "Super U", 108, 8),
        ("r3", "M", 1989, 3, "Pedro Delgado", None, 200, 100),
    ]
    for row_id, g, y, rank, rider, team, tot, gap in rows:
        c.execute("INSERT INTO riders VALUES (?,?,?,?,?,?,?,?,3285,21,'time',true)",
                  [row_id, g, y, rank, rider, team, tot, gap])
    c.execute("""INSERT INTO stages VALUES
                 ('s1','M',1989,'1','Luxembourg','Luxembourg','Greg LeMond',
                  'Greg LeMond','Sean Kelly','Gert-Jan Theunisse','Fabrice Philipot')""")
    yield c
    c.close()


def test_edition_chunk_text_carries_citation_tags(mem):
    chunk = corpus._edition_chunk(mem, 1989, "M")
    assert chunk.id == "e1989M"
    assert chunk.chunk_type == "edition"
    assert "won by Greg LeMond (ADR)." in chunk.text
    assert "Winning margin 8 seconds [e1989M.margin_seconds]." in chunk.text
    assert "Distance 3285.0 km [e1989M.distance_km] over 21 stages [e1989M.num_stages]."\
        in chunk.text
    assert "Podium: 1 Greg LeMond, 2 Laurent Fignon, 3 Pedro Delgado." in chunk.text
    assert "Jerseys — yellow: Greg LeMond" in chunk.text
    assert chunk.row_ids == ["r1", "r2", "r3"]
    assert (chunk.year, chunk.gender) == (1989, "M")


def test_edition_chunk_none_when_no_winner(mem):
    assert corpus._edition_chunk(mem, 1904, "M") is None


def test_edition_chunk_women_label(mem):
    mem.execute("INSERT INTO riders VALUES "
                "('w1','W',2023,1,'Demi Vollering','SD Worx',10,0,NULL,NULL,'time',true)")
    chunk = corpus._edition_chunk(mem, 2023, "W")
    assert chunk.text.startswith("2023 Tour de France (women):")
    assert "Distance" not in chunk.text  # no distance_km -> no distance sentence


def test_career_chunks_one_per_rider_and_gender(mem):
    chunks = corpus._career_chunks(mem)
    assert {c.chunk_type for c in chunks} == {"career"}
    lemond = next(c for c in chunks if c.id == "c:M:Greg LeMond")
    assert lemond.text == ("Greg LeMond (men): rode 1 editions 1989-1989, "
                           "best GC finish 1, 1 overall win(s).")
    assert lemond.row_ids == [] and lemond.year is None


def test_stage_chunks_include_route_when_known(mem):
    chunk = corpus._stage_chunks(mem)[0]
    assert chunk.id == "s:s1"
    assert chunk.text == "1989 stage 1 Luxembourg to Luxembourg: won by Greg LeMond."
    assert chunk.row_ids == ["s1"]


def test_stage_chunk_without_route(mem):
    mem.execute("INSERT INTO stages VALUES "
                "('s2','M',1989,'2',NULL,NULL,'Acacio da Silva',NULL,NULL,NULL,NULL)")
    chunk = next(c for c in corpus._stage_chunks(mem) if c.id == "s:s2")
    assert chunk.text == "1989 stage 2: won by Acacio da Silva."


def test_build_corpus_covers_all_granularities(mem):
    chunks = corpus.build_corpus(mem)
    types = {c.chunk_type for c in chunks}
    assert types == {"edition", "career", "stage"}
    assert len({c.id for c in chunks}) == len(chunks)  # ids are unique (index requires it)
