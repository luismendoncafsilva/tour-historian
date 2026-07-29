"""Deterministic facts module (Decision 3) — the ONLY place facts are computed.

Both the SQL answer path and the corpus generator call these pure functions, so
narrative text and SQL answers cannot disagree. Every accessor returns rows that
carry their `row_id`, and `to_fields()` turns a result into the citation dict the
groundedness gate (guardrails.grounded) checks against.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

from .config import load_config

JERSEY_COLUMNS = {
    "yellow": "yellow_jersey",
    "green": "green_jersey",
    "polka": "polka_jersey",
    "white": "white_jersey",
}


@dataclass(frozen=True)
class Field:
    """A single cited numeric fact: value + unit + semantic role."""
    value: float
    unit: str
    role: str


@dataclass(frozen=True)
class GCRow:
    row_id: str
    rank: int
    rider: str
    team: str | None
    total_seconds: int | None
    gap_seconds: int | None


@dataclass(frozen=True)
class CareerRow:
    rider: str
    gender: str
    editions: int
    best_rank: int | None
    wins: int
    first_year: int | None
    last_year: int | None


def gc_standings(conn: duckdb.DuckDBPyConnection, year: int, gender: str = "M",
                 top: int = 10) -> list[GCRow]:
    rows = conn.execute(
        """SELECT row_id, rank, rider, team, total_seconds, gap_seconds
           FROM riders
           WHERE year = ? AND gender = ? AND result_type = 'time' AND is_finisher
           ORDER BY rank LIMIT ?""",
        [year, gender, top],
    ).fetchall()
    return [GCRow(*r) for r in rows]


def winner(conn: duckdb.DuckDBPyConnection, year: int, gender: str = "M") -> GCRow | None:
    rows = gc_standings(conn, year, gender, top=1)
    return rows[0] if rows else None


def winning_margin_seconds(conn: duckdb.DuckDBPyConnection, year: int,
                           gender: str = "M") -> int | None:
    row = conn.execute(
        """SELECT gap_seconds FROM riders
           WHERE year = ? AND gender = ? AND result_type = 'time' AND rank = 2""",
        [year, gender],
    ).fetchone()
    return row[0] if row else None


def jersey_holder(conn: duckdb.DuckDBPyConnection, year: int, jersey: str,
                  gender: str = "M") -> str | None:
    """Final-stage holder of a jersey. Returns None (answer layer refuses) when the
    jersey did not exist that year, per config.jersey_intro."""
    jersey = jersey.lower()
    if jersey not in JERSEY_COLUMNS:
        return None
    intro = load_config().jersey_intro.get(jersey)
    if intro is not None and year < intro:
        return None
    col = JERSEY_COLUMNS[jersey]
    row = conn.execute(
        f"""SELECT {col} FROM stages
            WHERE year = ? AND gender = ? AND {col} IS NOT NULL
            ORDER BY TRY_CAST(stage AS INTEGER) DESC NULLS LAST LIMIT 1""",
        [year, gender],
    ).fetchone()
    return row[0] if row else None


_CAREER_SELECT = """
    SELECT rider, gender,
           count(*) AS editions,
           min(rank) FILTER (WHERE is_finisher) AS best_rank,
           count(*) FILTER (WHERE rank = 1 AND is_finisher) AS wins,
           min(year) AS first_year, max(year) AS last_year
    FROM riders WHERE {where} GROUP BY rider, gender
"""


def career_rows(conn: duckdb.DuckDBPyConnection,
                rider: str | None = None) -> list[CareerRow]:
    """Career aggregates, for one rider or for every rider in the data."""
    where = "upper(rider) = upper(?)" if rider is not None else "rider IS NOT NULL"
    rows = conn.execute(_CAREER_SELECT.format(where=where),
                        [rider] if rider is not None else []).fetchall()
    return [CareerRow(*r) for r in rows]


def rider_career(conn: duckdb.DuckDBPyConnection, rider: str) -> CareerRow | None:
    rows = career_rows(conn, rider)
    return rows[0] if rows else None


def edition_summary(conn: duckdb.DuckDBPyConnection, year: int,
                    gender: str = "M") -> dict:
    """Everything the corpus needs for one edition, all from canonical accessors."""
    top = gc_standings(conn, year, gender, top=10)
    dist = conn.execute(
        "SELECT max(distance_km), max(num_stages) FROM riders WHERE year=? AND gender=?",
        [year, gender],
    ).fetchone()
    return {
        "year": year,
        "gender": gender,
        "winner": top[0] if top else None,
        "margin_seconds": winning_margin_seconds(conn, year, gender),
        "podium": top[:3],
        "distance_km": dist[0] if dist else None,
        "num_stages": dist[1] if dist else None,
        "jerseys": {j: jersey_holder(conn, year, j, gender) for j in JERSEY_COLUMNS},
    }


def to_fields(prefix: str, mapping: dict[str, tuple[float, str, str]]) -> dict[str, Field]:
    """Build a citation dict {f'{prefix}.{name}': Field(value, unit, role)}."""
    return {f"{prefix}.{name}": Field(v, unit, role)
            for name, (v, unit, role) in mapping.items()}


def edition_fields(summary: dict) -> dict[str, Field]:
    """Citation fields for an edition summary (used by guardrails.grounded)."""
    out: dict[str, tuple[float, str, str]] = {"year": (summary["year"], "year", "edition_year")}
    if summary["margin_seconds"] is not None:
        out["margin_seconds"] = (summary["margin_seconds"], "seconds", "winning_margin")
    if summary["distance_km"] is not None:
        out["distance_km"] = (summary["distance_km"], "km", "distance")
    if summary["num_stages"] is not None:
        out["num_stages"] = (summary["num_stages"], "count", "stage_count")
    return to_fields(f"e{summary['year']}{summary['gender']}", out)
