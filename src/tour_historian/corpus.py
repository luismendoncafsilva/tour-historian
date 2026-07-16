"""Deterministic corpus generation (Decision 1 + 5).

Every chunk is generated from the facts module (never re-derived), carries the
row_ids it rests on, and embeds field citation tags so the narrator can reuse them.
Three granularities: edition, rider-career, stage.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

from . import facts


@dataclass
class Chunk:
    id: str
    text: str
    chunk_type: str            # "edition" | "career" | "stage"
    row_ids: list[str] = field(default_factory=list)
    year: int | None = None
    gender: str = "M"


def _edition_chunk(conn, year: int, gender: str) -> Chunk | None:
    s = facts.edition_summary(conn, year, gender)
    if s["winner"] is None:
        return None
    p = f"e{year}{gender}"
    w = s["winner"]
    parts = [f"{year} Tour de France ({'women' if gender=='W' else 'men'}):",
             f"won by {w.rider}" + (f" ({w.team})" if w.team else "") + "."]
    if s["margin_seconds"] is not None:
        parts.append(f"Winning margin {s['margin_seconds']} seconds [{p}.margin_seconds].")
    if s["distance_km"] is not None:
        parts.append(f"Distance {s['distance_km']} km [{p}.distance_km]"
                     + (f" over {s['num_stages']} stages [{p}.num_stages]."
                        if s["num_stages"] else "."))
    podium = ", ".join(f"{r.rank} {r.rider}" for r in s["podium"])
    parts.append(f"Podium: {podium}.")
    jerseys = ", ".join(f"{k}: {v}" for k, v in s["jerseys"].items() if v)
    if jerseys:
        parts.append(f"Jerseys — {jerseys}.")
    return Chunk(p, " ".join(parts), "edition",
                 [r.row_id for r in s["podium"]], year, gender)


def _career_chunks(conn) -> list[Chunk]:
    rows = conn.execute(
        """SELECT rider, gender, count(*) editions,
                  min(rank) FILTER (WHERE is_finisher) best,
                  count(*) FILTER (WHERE rank=1 AND is_finisher) wins,
                  min(year), max(year)
           FROM riders WHERE rider IS NOT NULL GROUP BY rider, gender
           HAVING count(*) >= 1""",
    ).fetchall()
    out = []
    for rider, gender, editions, best, wins, y0, y1 in rows:
        text = (f"{rider} ({'women' if gender=='W' else 'men'}): rode {editions} "
                f"editions {y0}-{y1}, best GC finish {best}, {wins} overall win(s).")
        out.append(Chunk(f"c:{gender}:{rider}", text, "career", [], None, gender))
    return out


def _stage_chunks(conn) -> list[Chunk]:
    rows = conn.execute(
        """SELECT row_id, gender, year, stage, start, finish, winner
           FROM stages WHERE winner IS NOT NULL""",
    ).fetchall()
    out = []
    for row_id, gender, year, stage, start, finish, winner in rows:
        route = f" {start} to {finish}" if start and finish else ""
        out.append(Chunk(f"s:{row_id}",
                         f"{year} stage {stage}{route}: won by {winner}.",
                         "stage", [row_id], year, gender))
    return out


def build_corpus(conn: duckdb.DuckDBPyConnection) -> list[Chunk]:
    chunks: list[Chunk] = []
    editions = conn.execute(
        "SELECT DISTINCT year, gender FROM riders ORDER BY year"
    ).fetchall()
    for year, gender in editions:
        c = _edition_chunk(conn, year, gender)
        if c:
            chunks.append(c)
    chunks.extend(_career_chunks(conn))
    chunks.extend(_stage_chunks(conn))
    return chunks
