"""Build the DuckDB file from the 4 raw CSVs.

Order (fixed, per DESIGN data flow): load -> stable row_id -> clean -> typed tables.
Men and women are unioned into `riders` and `stages` with a `gender` column.
Cleaning runs as registered DuckDB UDFs inside one CREATE TABLE AS SELECT per file
(fast; a Python executemany over ~13k rows takes ~70s and is avoided).
Run: python -m data.build_db
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tour_historian.cleaning import (  # noqa: E402
    classify_result_type,
    clean_jersey,
    normalize_team,
    split_winner,
    stable_row_id,
)
from tour_historian.config import load_config  # noqa: E402

logger = logging.getLogger(__name__)

CSV_FILES = ("men_riders.csv", "women_riders.csv", "men_stages.csv", "women_stages.csv")


def _register(con: duckdb.DuckDBPyConnection) -> None:
    reg = lambda name, fn, args, ret: con.create_function(  # noqa: E731
        name, fn, args, ret, null_handling="special"
    )
    reg("clean_team", normalize_team, ["VARCHAR"], "VARCHAR")
    reg("classify_rt", classify_result_type, ["VARCHAR"], "VARCHAR")
    reg("clean_jersey", clean_jersey, ["VARCHAR"], "VARCHAR")
    reg("winner_rider", lambda c: split_winner(c)[0], ["VARCHAR"], "VARCHAR")
    reg("winner_team", lambda c: split_winner(c)[1], ["VARCHAR"], "VARCHAR")
    reg("rider_rowid",
        lambda g, y, r, k: stable_row_id(g, y, r, k),
        ["VARCHAR", "INTEGER", "VARCHAR", "INTEGER"], "VARCHAR")
    reg("stage_rowid",
        lambda g, y, s, n: stable_row_id(g, y, s, n),
        ["VARCHAR", "INTEGER", "VARCHAR", "BIGINT"], "VARCHAR")


def _riders_select(gender: str) -> str:
    return f"""
    SELECT rider_rowid('{gender}', TRY_CAST("Year" AS INTEGER), "Rider",
                       TRY_CAST("Rank" AS INTEGER)) AS row_id,
           '{gender}' AS gender,
           TRY_CAST("Year" AS INTEGER) AS year,
           TRY_CAST("Rank" AS INTEGER) AS rank,
           "Rider" AS rider,
           "Rider No." AS rider_no,
           clean_team("Team") AS team,
           "Times" AS times,
           "Gap" AS gap,
           TRY_CAST("Distance (km)" AS INTEGER) AS distance_km,
           TRY_CAST("Number of stages" AS INTEGER) AS num_stages,
           classify_rt("ResultType") AS result_type,
           TRY_CAST("TotalSeconds" AS BIGINT) AS total_seconds,
           TRY_CAST("GapSeconds" AS BIGINT) AS gap_seconds,
           (classify_rt("ResultType") = 'time'
            AND COALESCE(TRY_CAST("TotalSeconds" AS BIGINT), 0) > 0) AS is_finisher
    FROM read_csv_auto(?, all_varchar=true, header=true)
    """


def _stages_select(gender: str, leader_expr: str) -> str:
    # A row ordinal disambiguates genuine duplicates (multiple winners per stage,
    # transfer rows, exact dup scrape rows) so every stage row_id is unique.
    return f"""
    SELECT stage_rowid('{gender}', TRY_CAST("Year" AS INTEGER), "Stages", _rn) AS row_id,
           '{gender}' AS gender,
           TRY_CAST("Year" AS INTEGER) AS year,
           TRY_CAST("TotalTDFDistance" AS INTEGER) AS total_distance,
           "Stages" AS stage,
           "Start" AS start,
           "End" AS finish,
           winner_rider("Winner of stage") AS winner,
           winner_team("Winner of stage") AS winner_team,
           clean_jersey("Yellow Jersey") AS yellow_jersey,
           clean_jersey("Green jersey") AS green_jersey,
           clean_jersey("Polka-dot jersey") AS polka_jersey,
           clean_jersey("White jersey") AS white_jersey,
           {leader_expr} AS leader
    FROM (SELECT *, row_number() OVER () AS _rn
          FROM read_csv_auto(?, all_varchar=true, header=true))
    """


def build(config_path: str | None = None) -> None:
    cfg = load_config(config_path)
    db_path = cfg.path("db_path")
    raw = cfg.path("raw_dir")
    missing = [name for name in CSV_FILES if not (raw / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"missing source CSV(s) in {raw}: {', '.join(missing)} — "
            "run `python data/fetch_data.py` first."
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for p in (db_path, db_path.with_suffix(db_path.suffix + ".wal")):
        p.unlink(missing_ok=True)

    con = duckdb.connect(str(db_path))
    try:
        _register(con)

        con.execute(f"CREATE TABLE riders AS {_riders_select('M')}",
                    [str(raw / "men_riders.csv")])
        con.execute(f"INSERT INTO riders {_riders_select('W')}",
                    [str(raw / "women_riders.csv")])
        con.execute(f"CREATE TABLE stages AS {_stages_select('M', 'clean_jersey(\"Leader\")')}",
                    [str(raw / "men_stages.csv")])
        con.execute(f"INSERT INTO stages {_stages_select('W', 'CAST(NULL AS VARCHAR)')}",
                    [str(raw / "women_stages.csv")])

        nr = con.execute("SELECT count(*) FROM riders").fetchone()[0]
        ns = con.execute("SELECT count(*) FROM stages").fetchone()[0]
        dupes = con.execute(
            "SELECT count(*) - count(DISTINCT row_id) FROM riders"
        ).fetchone()[0]
    finally:
        con.close()
    logger.info("riders=%s stages=%s riders_row_id_collisions=%s", nr, ns, dupes)
    logger.info("db -> %s", db_path)
    # Colliding row_ids would silently break citations (two rows sharing an id), so
    # the build fails instead of reporting the collision count and moving on.
    if dupes:
        raise ValueError(
            f"{dupes} colliding riders.row_id value(s) — citations would be ambiguous; "
            "the natural key in cleaning.stable_row_id needs another component."
        )
    if not nr or not ns:
        raise ValueError(f"build produced empty tables (riders={nr}, stages={ns})")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    build()
