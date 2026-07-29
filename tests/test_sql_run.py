"""Generation / execution half of tools/sql.py (the guard itself: test_sql_guard.py).

The Anthropic client is faked, so generate_sql + run_sql (including the
self-correction retry) are exercised offline.
"""

import contextlib

import duckdb
import pytest
from fakes import install_fake_anthropic

from tour_historian.tools import sql as sqltool


def test_numbers_from_rows_normalizes_ints_and_floats():
    nums = sqltool._numbers_from_rows([(8, 3285.0, 12.5, "LeMond", None)])
    assert nums == {"8", "3285", "12.5"}


def test_numbers_from_rows_empty():
    assert sqltool._numbers_from_rows([]) == set()


def test_generate_sql_strips_fences_and_trailing_semicolon(monkeypatch):
    calls = install_fake_anthropic(monkeypatch, ["```sql\nSELECT 1;\n```"])
    assert sqltool.generate_sql("who won in 1989?") == "SELECT 1"
    assert calls[0]["messages"][0]["content"] == "who won in 1989?"


def test_generate_sql_feeds_previous_error_back(monkeypatch):
    calls = install_fake_anthropic(monkeypatch, ["SELECT 1"])
    sqltool.generate_sql("who won?", previous_error="BinderError: no column x")
    content = calls[0]["messages"][0]["content"]
    assert "BinderError: no column x" in content and "Fix it." in content


@pytest.fixture
def fake_conn(monkeypatch):
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE riders(row_id VARCHAR, rider VARCHAR, gap_seconds INTEGER)")
    conn.execute("INSERT INTO riders VALUES ('r2', 'Laurent Fignon', 8)")
    monkeypatch.setattr(sqltool, "query_conn",
                        lambda: contextlib.nullcontext(conn))
    return conn


def test_execute_with_timeout_returns_columns_and_rows(fake_conn):
    cols, rows = sqltool._execute_with_timeout(fake_conn, "SELECT rider FROM riders", 5.0)
    assert (cols, rows) == (["rider"], [("Laurent Fignon",)])


def test_run_sql_happy_path(monkeypatch, fake_conn):
    install_fake_anthropic(monkeypatch, ["SELECT row_id, gap_seconds FROM riders"])
    res = sqltool.run_sql("margin in 1989?")
    assert res.columns == ["row_id", "gap_seconds"]
    assert res.rows == [("r2", 8)]
    assert res.numbers == {"8"}


def test_run_sql_retries_after_unsafe_query(monkeypatch, fake_conn):
    calls = install_fake_anthropic(
        monkeypatch, ["DROP TABLE riders", "SELECT rider FROM riders"])
    res = sqltool.run_sql("margin in 1989?")
    assert res.rows == [("Laurent Fignon",)]
    assert len(calls) == 2
    assert "UnsafeSQL" in calls[1]["messages"][0]["content"]


def test_run_sql_raises_after_retries_exhausted(monkeypatch, fake_conn):
    install_fake_anthropic(monkeypatch, ["SELECT * FROM secrets"])
    with pytest.raises(sqltool.UnsafeSQL, match="could not produce a safe, valid query"):
        sqltool.run_sql("read the secrets table")


def test_run_sql_reports_execution_errors(monkeypatch, fake_conn):
    install_fake_anthropic(monkeypatch, ["SELECT nope FROM riders"])
    with pytest.raises(sqltool.UnsafeSQL, match="Error"):
        sqltool.run_sql("bad column", max_retries=0)
