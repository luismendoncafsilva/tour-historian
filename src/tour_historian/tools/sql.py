"""Guarded, read-only text-to-SQL — the sole authority for facts/numbers/rankings.

The guard is an ALLOWLIST (Pattern 2, hardened after a /codex consult and verified
against sqlglot 30.x): only SELECT/UNION/INTERSECT/EXCEPT roots, only the `riders`
and `stages` tables, no external-file functions. The table allowlist is the primary
control — a query that can only read `riders`/`stages` cannot read files, regardless
of how sqlglot types `read_csv`.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from ..config import load_config
from ..db import query_conn
from ..llm import complete
from ..text import format_number


class UnsafeSQL(ValueError):
    pass


def _classes(*names: str) -> tuple[type, ...]:
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


_QUERY_ROOTS = _classes("Select", "Union", "Intersect", "Except")
_BANNED_STMTS = _classes("Insert", "Update", "Delete", "Create", "Drop", "Alter",
                         "Command", "Pragma", "Set", "Copy", "Attach", "Detach",
                         "Export", "Install", "Load")
_EXTERNAL_FUNC_CLASSES = _classes("ReadCSV", "ReadParquet", "ReadJSON", "Glob")
# File/IO readers, extension loaders, dynamic-SQL evaluators, environment and
# catalog introspection: none are needed to answer questions about riders/stages.
_BANNED_FUNC_NAMES = {"read_csv", "read_csv_auto", "read_parquet", "read_json",
                      "read_json_auto", "read_ndjson", "read_text", "read_blob",
                      "parquet_scan", "csv_scan", "sniff_csv", "glob",
                      "install", "load", "getenv", "query", "query_table",
                      "duckdb_settings", "duckdb_extensions", "current_setting"}


def _unwrap(node: exp.Expression) -> exp.Expression:
    while isinstance(node, exp.Paren):
        node = node.this
    return node.this if isinstance(node, exp.Subquery) else node


def _func_names(fn: exp.Func) -> set[str]:
    names = {type(fn).__name__.lower()}
    try:
        names.add(fn.sql_name().lower())
    except Exception:
        pass
    if fn.name:
        names.add(fn.name.lower())
    return names


def assert_safe_select(sql: str) -> None:
    cfg = load_config()
    allowed = {t.lower() for t in cfg.sql.allowed_tables}
    parsed = sqlglot.parse(sql, read="duckdb")
    if len(parsed) != 1 or parsed[0] is None:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = _unwrap(parsed[0])
    if not isinstance(tree, _QUERY_ROOTS):
        raise UnsafeSQL("only SELECT / UNION / INTERSECT / EXCEPT queries are allowed")
    # CTE aliases are local names, not real tables — allow references to them.
    allowed = allowed | {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for node in tree.walk():
        if isinstance(node, _BANNED_STMTS) or isinstance(node, _EXTERNAL_FUNC_CLASSES):
            raise UnsafeSQL(f"not permitted: {type(node).__name__}")
        if isinstance(node, exp.Func) and (_func_names(node) & _BANNED_FUNC_NAMES):
            raise UnsafeSQL(f"function not permitted: {node.sql_name()}")
        if isinstance(node, exp.Table):
            if node.db or node.catalog:
                raise UnsafeSQL("qualified table names are not permitted")
            if node.name.lower() not in allowed:
                raise UnsafeSQL(f"table not permitted: {node.name}")
    if not tree.find(exp.Table):
        # No allowlisted table -> nothing legitimate to read (e.g. `SELECT some_func()`).
        raise UnsafeSQL("query must read riders/stages")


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
                out.add(format_number(v))
    return out


def generate_sql(question: str, previous_error: str | None = None) -> str:
    """LLM step (Anthropic). Separated from the guard so the guard is testable offline."""
    user = question if not previous_error else (
        f"{question}\n\nYour previous SQL failed with: {previous_error}\nFix it."
    )
    sql = complete(load_config().models.llm_sql, _SYSTEM, user, max_tokens=500)
    return sql.rstrip(";")


def _execute_with_timeout(conn, sql: str, timeout_s: float):
    """DuckDB has no statement_timeout; a watchdog thread interrupts a runaway query."""
    import threading

    timer = threading.Timer(timeout_s, conn.interrupt)
    timer.start()
    try:
        rel = conn.execute(sql)
        return [d[0] for d in rel.description], rel.fetchall()
    finally:
        timer.cancel()


def run_sql(question: str, max_retries: int = 1) -> SqlResult:
    """Generate -> guard -> execute (with a watchdog timeout), one self-correction retry."""
    cfg = load_config()
    error: str | None = None
    with query_conn() as conn:
        for _ in range(max_retries + 1):
            sql = generate_sql(question, error)
            try:
                assert_safe_select(sql)
                cols, rows = _execute_with_timeout(conn, sql, cfg.sql.statement_timeout_s)
                return SqlResult(sql, cols, rows, _numbers_from_rows(rows))
            except Exception as e:  # noqa: BLE001 - feed the error back for one retry
                error = f"{type(e).__name__}: {e}"
        raise UnsafeSQL(f"could not produce a safe, valid query: {error}")
