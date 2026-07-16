"""Shared entity resolution (single module used by SQL binding AND retrieval).

Aliases + nicknames + accent/casing folding + fuzzy match with a confidence
threshold that REFUSES rather than silently mismapping (Codex #8 / T8).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz

from .config import load_config
from .db import open_query_conn

# Nicknames and common spellings -> a fragment of the canonical uppercase name.
ALIASES: dict[str, str] = {
    "the badger": "hinault",
    "the cannibal": "merckx",
    "the professor": "fignon",
    "pogacar": "pogačar",
    "the pirate": "pantani",
    "big mig": "indurain",
    "miguel indurain": "indurain",
}


@dataclass(frozen=True)
class Resolution:
    query: str
    match: str | None      # canonical rider name, or None if below threshold
    score: float
    resolved: bool


def fold(text: str) -> str:
    """Lowercase + strip accents so 'Pogačar' == 'pogacar'."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip()


@lru_cache(maxsize=1)
def _riders(db_path: str) -> tuple[str, ...]:
    conn = open_query_conn(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT rider FROM riders WHERE rider IS NOT NULL").fetchall()
    finally:
        conn.close()
    return tuple(r[0] for r in rows)


def resolve(name: str, db_path: str | None = None,
            threshold: float | None = None) -> Resolution:
    cfg = load_config()
    path = db_path or str(cfg.path("db_path"))
    thresh = cfg.entity.fuzzy_threshold if threshold is None else threshold

    q = fold(name)
    for alias, canonical_fragment in ALIASES.items():
        if alias in q:
            q = canonical_fragment
            break

    candidates = _riders(path)
    best_name: str | None = None
    best_score = 0.0
    for c in candidates:
        fc = fold(c)
        # max of complementary scorers: token_set handles reordering, partial handles
        # surname-only queries ("pogacar" in "tadej pogacar"), WRatio is the balanced base.
        s = max(fuzz.WRatio(q, fc), fuzz.token_set_ratio(q, fc),
                fuzz.partial_ratio(q, fc)) / 100.0
        if s > best_score:
            best_score, best_name = s, c
    resolved = best_name is not None and best_score >= thresh
    return Resolution(name, best_name if resolved else None, best_score, resolved)
