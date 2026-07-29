"""Constrained read-only DuckDB connection factory (Decision 4).

External access and extension autoloading are OFF so a model-generated SELECT
cannot read files or pull extensions. The SQL guard (tools/sql.py) is the parser
layer on top of this engine layer.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import duckdb

from .config import load_config


def open_query_conn(db_path: str | None = None) -> duckdb.DuckDBPyConnection:
    cfg = load_config()
    path = db_path or str(cfg.path("db_path"))
    return duckdb.connect(
        path,
        read_only=True,
        config={
            "enable_external_access": "false",
            "autoload_known_extensions": "false",
            "autoinstall_known_extensions": "false",
        },
    )
    # Note: DuckDB has no `statement_timeout` config; the query timeout is enforced
    # in tools/sql.run_sql via a watchdog thread calling conn.interrupt().


@contextmanager
def query_conn(db_path: str | None = None) -> Iterator[duckdb.DuckDBPyConnection]:
    """open_query_conn() as a context manager, so callers never leak a connection."""
    conn = open_query_conn(db_path)
    try:
        yield conn
    finally:
        conn.close()
