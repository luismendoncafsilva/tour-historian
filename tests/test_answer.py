"""Orchestration (answer.py): gate -> route -> tool -> groundedness.

The router / SQL / RAG tools are stubbed, so every branch is exercised offline.
"""

import contextlib

import duckdb
import pytest

from tour_historian import answer as ans
from tour_historian import router
from tour_historian.corpus import Chunk
from tour_historian.tools import sql as sqltool


def _decision(route, reason="r"):
    return router.RouteDecision(route, reason)


@pytest.fixture
def routed(monkeypatch):
    def _set(route, reason="r"):
        monkeypatch.setattr(ans.router, "route", lambda q: _decision(route, reason))
    return _set


def test_causal_question_refused_before_routing(monkeypatch):
    monkeypatch.setattr(ans.router, "route", lambda q: pytest.fail("router must not run"))
    a = ans.answer("Why did Fignon lose in 1989?")
    assert (a.route, a.refused, a.why) == ("refuse", True, "answerability taxonomy")


def test_out_of_scope_route_refuses(routed):
    routed("refuse", "not about the Tour")
    a = ans.answer("What is the capital of France?")
    assert a.refused and a.route == "refuse" and a.why == "not about the Tour"


def test_clarify_route_asks_for_year_and_gender(routed):
    routed("clarify")
    a = ans.answer("Who won the Tour?")
    assert a.route == "clarify" and a.refused is False
    assert "which year" in a.text


def test_sql_route_formats_rows_and_citations(monkeypatch, routed):
    routed("sql")
    res = sqltool.SqlResult("SELECT row_id, rider FROM riders",
                            ["row_id", "rider"],
                            [("r1", "Greg LeMond"), ("r2", None)], {"8"})
    monkeypatch.setattr(ans.sqltool, "run_sql", lambda q: res)
    a = ans.answer("Who won the 1989 Tour?")
    assert a.route == "sql" and a.refused is False
    assert a.text.splitlines() == ["row_id | rider", "r1 | Greg LeMond", "r2 | "]
    assert a.citations == ["r1", "r2"]
    assert a.sql == res.sql
    assert a.caveat is None


def test_sql_route_superlative_gets_cross_era_caveat(monkeypatch, routed):
    routed("sql")
    monkeypatch.setattr(ans.sqltool, "run_sql",
                        lambda q: sqltool.SqlResult("SELECT 1", ["n"], [(1,)], {"1"}))
    a = ans.answer("What was the smallest winning margin ever?")
    assert a.caveat is not None and "cross-era" in a.caveat


def test_sql_route_empty_result_is_refused(monkeypatch, routed):
    routed("sql")
    monkeypatch.setattr(ans.sqltool, "run_sql",
                        lambda q: sqltool.SqlResult("SELECT 1", ["n"], [], set()))
    a = ans.answer("Who won the 1500 Tour?")
    assert a.refused and a.why == "empty result" and a.route == "sql"


def test_sql_route_truncates_to_20_rows(monkeypatch, routed):
    routed("sql")
    rows = [(f"r{i}", i) for i in range(30)]
    monkeypatch.setattr(ans.sqltool, "run_sql",
                        lambda q: sqltool.SqlResult("SELECT 1", ["row_id", "n"], rows, set()))
    a = ans.answer("List the standings")
    assert len(a.text.splitlines()) == 21  # header + 20 rows
    assert len(a.citations) == 20


# ---- rag branch --------------------------------------------------------------


def _stub_rag(monkeypatch, chunks, text):
    from tour_historian.tools import rag as ragtool

    monkeypatch.setattr(ragtool, "retrieve", lambda q: chunks)
    monkeypatch.setattr(ragtool, "narrate", lambda q, cs: text)


@pytest.fixture
def edition_conn(monkeypatch):
    conn = duckdb.connect(":memory:")
    conn.execute("""CREATE TABLE riders(row_id VARCHAR, gender VARCHAR, year INTEGER,
                      rank INTEGER, rider VARCHAR, team VARCHAR, total_seconds BIGINT,
                      gap_seconds BIGINT, distance_km DOUBLE, num_stages INTEGER,
                      result_type VARCHAR, is_finisher BOOLEAN)""")
    conn.execute("""CREATE TABLE stages(row_id VARCHAR, gender VARCHAR, year INTEGER,
                      stage VARCHAR, yellow_jersey VARCHAR, green_jersey VARCHAR,
                      polka_jersey VARCHAR, white_jersey VARCHAR)""")
    conn.execute("INSERT INTO riders VALUES "
                 "('r1','M',1989,1,'Greg LeMond','ADR',100,0,3285,21,'time',true)")
    conn.execute("INSERT INTO riders VALUES "
                 "('r2','M',1989,2,'Laurent Fignon','Super U',108,8,3285,21,'time',true)")
    monkeypatch.setattr(ans, "query_conn", lambda: contextlib.nullcontext(conn))
    yield conn
    conn.close()


def test_rag_route_grounded_answer(monkeypatch, routed, edition_conn):
    routed("rag")
    chunk = Chunk("e1989M", "Winning margin 8 seconds [e1989M.margin_seconds].",
                  "edition", ["r1", "r2"], 1989, "M")
    _stub_rag(monkeypatch, [chunk],
              "In 1989 the margin was 8 seconds [e1989M.margin_seconds].")
    a = ans.answer("Tell me the story of the 1989 Tour")
    assert a.route == "rag" and a.refused is False
    assert a.citations == ["r1", "r2"]
    assert a.why.startswith("narrated from retrieved chunks")


def test_rag_route_hallucinated_number_is_refused(monkeypatch, routed, edition_conn):
    routed("rag")
    chunk = Chunk("e1989M", "Winning margin 8 seconds [e1989M.margin_seconds].",
                  "edition", ["r1"], 1989, "M")
    _stub_rag(monkeypatch, [chunk], "There were 47 crashes that year.")
    a = ans.answer("Tell me the story of the 1989 Tour")
    assert a.refused and a.why == "failed groundedness gate"


def test_rag_route_no_chunks_is_refused(monkeypatch, routed):
    routed("rag")
    _stub_rag(monkeypatch, [], "unused")
    a = ans.answer("Tell me the story of the 1789 Tour")
    assert a.refused and a.why == "no chunks retrieved"


def test_rag_fields_collects_edition_fields_and_free_numbers(edition_conn):
    chunks = [
        Chunk("e1989M", "Distance 3285 km [e1989M.distance_km].", "edition",
              ["r1"], 1989, "M"),
        Chunk("e1989M-dup", "Winning margin 8 seconds [e1989M.margin_seconds].",
              "edition", ["r2"], 1989, "M"),
        Chunk("c:M:LeMond", "Greg LeMond (men): rode 1 editions.", "career", [], None, "M"),
    ]
    fields, free = ans._rag_fields(chunks)
    assert set(fields) == {"e1989M.year", "e1989M.margin_seconds",
                           "e1989M.distance_km", "e1989M.num_stages"}
    assert "1989" in free                      # chunk years are free numbers
    assert {str(i) for i in range(1, 11)} <= free
    # numbers inside citation tags are not harvested as free numbers
    assert "3285" not in free and "8" in free
