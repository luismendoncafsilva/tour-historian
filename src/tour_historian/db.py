"""Constrained read-only DuckDB connection factory (Decision 4).

External access and extension autoloading are OFF so a model-generated SELECT
cannot read files or pull extensions. The SQL guard (tools/sql.py) is the parser
layer on top of this engine layer.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from .config import load_config
from .errors import DatabaseNotBuiltError


# DuckDB has no `statement_timeout` config; the query timeout is enforced in
# tools/sql.run_sql via a watchdog thread calling conn.interrupt().
def open_query_conn(db_path: str | None = None) -> duckdb.DuckDBPyConnection:
    cfg = load_config()
    path = db_path or str(cfg.path("db_path"))
    if not Path(path).exists():
        raise DatabaseNotBuiltError(
            f"DuckDB file not found at {path} — run `python data/fetch_data.py` "
            "then `make build`."
        )
    try:
        return duckdb.connect(
            path,
            read_only=True,
            config={
                "enable_external_access": "false",
                "autoload_known_extensions": "false",
                "autoinstall_known_extensions": "false",
            },
        )
    except duckdb.Error as e:
        raise DatabaseNotBuiltError(f"cannot open DuckDB file {path}: {e}") from e
