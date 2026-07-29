"""Guarded, read-only text-to-SQL — the sole authority for facts/numbers/rankings.

The guard is an ALLOWLIST (Pattern 2, hardened after a /codex consult and verified
against sqlglot 30.x): only SELECT/UNION/INTERSECT/EXCEPT roots, only the `riders`
and `stages` tables, no external-file functions. The table allowlist is the primary
control — a query that can only read `riders`/`stages` cannot read files, regardless
of how sqlglot types `read_csv`.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

import duckdb
import sqlglot
from sqlglot import exp

from ..config import load_config
from ..db import open_query_conn
from ..errors import LLMError, SqlGenerationError, SqlTimeoutError, TourHistorianError

logger = logging.getLogger(__name__)


class UnsafeSQL(TourHistorianError, ValueError):
    pass


def _classes(*names: str) -> tuple[type, ...]:
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


_QUERY_ROOTS = _classes("Select", "Union", "Intersect", "Except")
_BANNED_STMTS = _classes("Insert", "Update", "Delete", "Create", "Drop", "Alter",
                         "Command", "Pragma", "Set", "Copy", "Attach", "Detach",
                         "Export", "Install", "Load")
_EXTERNAL_FUNC_CLASSES = _classes("ReadCSV", "ReadParquet", "ReadJSON", "Glob")
_BANNED_FUNC_NAMES = {"read_csv", "read_csv_auto", "read_parquet", "read_json",
                      "read_json_auto", "read_ndjson", "glob", "install", "load"}


def _unwrap(node: exp.Expression) -> exp.Expression:
    while isinstance(node, exp.Paren):
        node = node.this
    return node.this if isinstance(node, exp.Subquery) else node


def _func_names(fn: exp.Func) -> set[str]:
    names = {type(fn).__name__.lower()}
    try:
        names.add(fn.sql_name().lower())
    except (AttributeError, KeyError):  # anonymous/unnamed function nodes
        logger.debug("no sql_name for %s", type(fn).__name__)
    if fn.name:
        names.add(fn.name.lower())
    return names


def assert_safe_select(sql: str) -> None:
    cfg = load_config()
    allowed = {t.lower() for t in cfg.sql.allowed_tables}
    try:
        parsed = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"query does not parse: {e}") from e
    if len(parsed) != 1 or parsed[0] is None:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = _unwrap(parsed[0])
    if not isinstance(tree, _QUERY_ROOTS):
        raise UnsafeSQL("only SELECT / UNION / INTERSECT / EXCEPT queries are allowed")
    # CTE aliases are local names, not real tables — allow references to them.
    allowed = allowed | {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for node in tree.walk():
        if isinstance(node, (*_BANNED_STMTS, *_EXTERNAL_FUNC_CLASSES)):
            raise UnsafeSQL(f"not permitted: {type(node).__name__}")
        banned = _func_names(node) & _BANNED_FUNC_NAMES if isinstance(node, exp.Func) else set()
        if banned:
            raise UnsafeSQL(f"function not permitted: {min(banned)}")
        if isinstance(node, exp.Table):
            if node.db or node.catalog:
                raise UnsafeSQL("qualified table names are not permitted")
            if node.name.lower() not in allowed:
                raise UnsafeSQL(f"table not permitted: {node.name}")


SCHEMA = """
Table riders(row_id, gender['M'|'W'], year, rank, rider, rider_no, team, times, gap,
  distance_km, num_stages, result_type['time'|'points'|'no-results'], total_seconds,
  gap_seconds, is_finisher). GC final standings; one row per rider per edition.
  Use result_type='time' AND is_finisher for GC classification. gap_seconds is the
  time behind the winner (0 for the winner).
Table stages(row_id, gender, year, total_distance, stage, start, finish, winner,
  winner_team, yellow_jersey, green_jersey, polka_jersey, white_jersey, leader).
Men 1903-2025; women 2022-2025. Default gender='M' unless the question says women.

Notes: `stage` is a STRING ("1".."21", sometimes "17.2"), so order stages by
TRY_CAST(stage AS INTEGER), never lexically. The jersey columns hold the holder AT
each stage; the OVERALL/final jersey winner of an edition is the value on the
highest-numbered stage where that column IS NOT NULL, e.g.:
  SELECT green_jersey FROM stages WHERE year=1989 AND gender='M'
    AND green_jersey IS NOT NULL ORDER BY TRY_CAST(stage AS INTEGER) DESC LIMIT 1.
""".strip()

_SYSTEM = (
    "You write ONE read-only DuckDB SELECT over tables `riders` and `stages` only. "
    "No other tables, no file functions, no DDL/DML. Return ONLY the SQL, no prose.\n\n"
    + SCHEMA
)


@dataclass
class SqlResult:
    sql: str
    columns: list[str]
    rows: list[tuple]
    numbers: set[str]        # every numeric string in the result (allowed free numbers)


def _numbers_from_rows(rows: list[tuple]) -> set[str]:
    out: set[str] = set()
    for row in rows:
        for v in row:
            if isinstance(v, (int, float)):
                out.add(str(int(v)) if float(v).is_integer() else str(v))
    return out


def generate_sql(question: str, previous_error: str | None = None) -> str:
    """LLM step (Anthropic). Separated from the guard so the guard is testable offline."""
    import anthropic

    cfg = load_config()
    client = anthropic.Anthropic(api_key=cfg.require_anthropic_api_key())
    user = question if not previous_error else (
        f"{question}\n\nYour previous SQL failed with: {previous_error}\nFix it."
    )
    try:
        msg = client.messages.create(
            model=cfg.models.llm_sql, max_tokens=500,
            system=_SYSTEM, messages=[{"role": "user", "content": user}],
        )
    except anthropic.AnthropicError as e:
        raise LLMError(f"SQL generation call failed: {type(e).__name__}: {e}") from e

    from ..llm import strip_fences, text_of
    sql = strip_fences(text_of(msg)).rstrip(";").strip()
    if not sql:
        raise LLMError("SQL generation returned an empty response")
    return sql


def _execute_with_timeout(conn, sql: str, timeout_s: float):
    """DuckDB has no statement_timeout; a watchdog thread interrupts a runaway query."""
    interrupted = threading.Event()

    def _interrupt() -> None:
        interrupted.set()
        conn.interrupt()

    timer = threading.Timer(timeout_s, _interrupt)
    timer.start()
    try:
        rel = conn.execute(sql)
        return [d[0] for d in rel.description], rel.fetchall()
    except duckdb.Error as e:
        if interrupted.is_set():
            raise SqlTimeoutError(f"query exceeded {timeout_s}s and was interrupted") from e
        raise
    finally:
        timer.cancel()


def run_sql(question: str, max_retries: int = 1) -> SqlResult:
    """Generate -> guard -> execute (with a watchdog timeout), one self-correction retry.

    Only errors the model can plausibly fix by rewriting its query (guard rejections
    and DuckDB errors) are retried; anything else — a failed LLM call, a missing
    database, a timeout — propagates so the caller sees the real cause instead of a
    generic "no safe query" message.
    """
    cfg = load_config()
    conn = open_query_conn()
    error: str | None = None
    last_exc: Exception | None = None
    try:
        for attempt in range(max_retries + 1):
            sql = generate_sql(question, error)
            try:
                assert_safe_select(sql)
                cols, rows = _execute_with_timeout(conn, sql, cfg.sql.statement_timeout_s)
                return SqlResult(sql, cols, rows, _numbers_from_rows(rows))
            except (UnsafeSQL, duckdb.Error) as e:
                last_exc = e
                error = f"{type(e).__name__}: {e}"
                logger.warning("generated SQL rejected (attempt %d/%d): %s | sql=%s",
                               attempt + 1, max_retries + 1, error, sql)
        raise SqlGenerationError(
            f"could not produce a safe, valid query after {max_retries + 1} "
            f"attempt(s); last error: {error}"
        ) from last_exc
    finally:
        conn.close()
