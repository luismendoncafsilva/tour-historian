"""Error propagation: nothing actionable is swallowed or mislabelled."""

import duckdb
import pytest

from tour_historian import errors
from tour_historian.config import load_config
from tour_historian.db import open_query_conn
from tour_historian.tools import sql as sqltool


def test_missing_config_raises_config_error(tmp_path):
    load_config.cache_clear()
    try:
        with pytest.raises(errors.ConfigError):
            load_config(str(tmp_path / "nope.yaml"))
    finally:
        load_config.cache_clear()


def test_invalid_config_raises_config_error(tmp_path):
    bad = tmp_path / "config.yaml"
    bad.write_text("db_path: x\n", encoding="utf-8")
    load_config.cache_clear()
    try:
        with pytest.raises(errors.ConfigError):
            load_config(str(bad))
    finally:
        load_config.cache_clear()


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = load_config()
    with pytest.raises(errors.MissingApiKeyError):
        cfg.require_anthropic_api_key()
    assert isinstance(errors.MissingApiKeyError("x"), errors.ConfigError)


def test_missing_db_raises_database_not_built(tmp_path):
    with pytest.raises(errors.DatabaseNotBuiltError):
        open_query_conn(str(tmp_path / "absent.duckdb"))


def test_unparseable_sql_is_unsafe():
    with pytest.raises(sqltool.UnsafeSQL):
        sqltool.assert_safe_select("SELECT FROM WHERE ;; )")


def _fake_conn(monkeypatch):
    """A real in-memory DuckDB with the two allowlisted tables, no file needed."""
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE riders(row_id VARCHAR, rider VARCHAR, year INTEGER)")
    conn.execute("CREATE TABLE stages(row_id VARCHAR, winner VARCHAR, year INTEGER)")
    monkeypatch.setattr(sqltool, "open_query_conn", lambda *a, **k: conn)
    return conn


def test_run_sql_propagates_llm_error(monkeypatch):
    """A failed generation call must surface as LLMError, not as 'no safe query'."""
    _fake_conn(monkeypatch)

    def boom(question, previous_error=None):
        raise errors.LLMError("upstream down")

    monkeypatch.setattr(sqltool, "generate_sql", boom)
    with pytest.raises(errors.LLMError):
        sqltool.run_sql("who won in 1989?")


def test_run_sql_retries_then_reports_generation_failure(monkeypatch):
    _fake_conn(monkeypatch)
    calls = []

    def unsafe(question, previous_error=None):
        calls.append(previous_error)
        return "DROP TABLE riders"

    monkeypatch.setattr(sqltool, "generate_sql", unsafe)
    with pytest.raises(errors.SqlGenerationError) as excinfo:
        sqltool.run_sql("who won in 1989?")
    assert len(calls) == 2                      # one self-correction retry
    assert calls[1] is not None                 # the error was fed back
    assert isinstance(excinfo.value.__cause__, sqltool.UnsafeSQL)


def test_run_sql_recovers_on_retry(monkeypatch):
    _fake_conn(monkeypatch)
    attempts = iter(["SELECT * FROM nope", "SELECT rider FROM riders"])
    monkeypatch.setattr(sqltool, "generate_sql",
                        lambda question, previous_error=None: next(attempts))
    res = sqltool.run_sql("who won in 1989?")
    assert res.sql == "SELECT rider FROM riders"


def test_timeout_reported_as_timeout(monkeypatch):
    conn = _fake_conn(monkeypatch)
    with pytest.raises(errors.SqlTimeoutError):
        sqltool._execute_with_timeout(
            conn, "SELECT count(*) FROM range(100000000000) t(x)", 0.05)
