"""Enumerated cleaning rules for known LeTourDataSet scrape errors.

Each rule is a pure function with a documented classification:
  patch    -> value is corrected in place
  exclude  -> row is kept but marked so facts/standings ignore it
  surface  -> value is normalized to an explicit sentinel the answer layer can flag

Every rule has a matching regression fixture in tests/test_cleaning.py.
"""

from __future__ import annotations

import hashlib
import re

# Rule 1 (patch): early editions use a placeholder team like "TDF 1903 ***"
#                 or "(Tdf 1903 ***)". Not a real team -> None.
_PLACEHOLDER_TEAM = re.compile(r"^\(?\s*tdf\s+\d{4}\s*\*+\s*\)?$", re.IGNORECASE)

# Rule 4 (patch): stage-winner cells embed the team in parens:
#   "Romain Bardet  (Team Dsm-Firmenich Postnl)" -> ("Romain Bardet", "Team Dsm-...")
_WINNER_TEAM = re.compile(r"^(?P<rider>.*?)\s*\((?P<team>.*)\)\s*$")

# Rule 2 (exclude): ResultType is a small closed vocabulary; anything else is a
#                   column-shift corruption (observed: "21", "15", "14").
_VALID_RESULT_TYPES = {"time", "points", "no-results"}


def normalize_team(team: str | None) -> str | None:
    """Rule 1 — placeholder teams become None; blanks become None."""
    if team is None:
        return None
    t = team.strip()
    if not t or _PLACEHOLDER_TEAM.match(t):
        return None
    return t


def classify_result_type(result_type: str | None) -> str:
    """Rule 2 — map to the closed vocabulary or 'malformed' (excluded from facts)."""
    if result_type is None:
        return "malformed"
    rt = result_type.strip().lower()
    return rt if rt in _VALID_RESULT_TYPES else "malformed"


def is_finisher(result_type: str, total_seconds: int | None) -> bool:
    """Rule 3 — 'no-results' rows (TotalSeconds == 0) are non-finishers, not
    0-second winners. Only 'time' rows with positive seconds count as GC finishers."""
    return classify_result_type(result_type) == "time" and bool(total_seconds)


def split_winner(cell: str | None) -> tuple[str | None, str | None]:
    """Rule 4 — split "<rider> (<team>)" into (rider, team); both may be None."""
    if cell is None:
        return None, None
    c = cell.strip()
    if not c:
        return None, None
    m = _WINNER_TEAM.match(c)
    if not m:
        return c, None
    rider = m.group("rider").strip() or None
    team = normalize_team(m.group("team"))
    return rider, team


_NULL_LITERALS = {"", "nan", "none", "null", "n/a", "na", "-"}


def clean_jersey(value: str | None) -> str | None:
    """Rule 5 — empty cells and scrape-artifact null literals ("Nan", "None", ...)
    become None (before a jersey existed, or DNF). Answerability uses
    config.jersey_intro to refuse pre-introduction questions."""
    if value is None:
        return None
    v = value.strip()
    return None if v.lower() in _NULL_LITERALS else v


def stable_row_id(*parts: object) -> str:
    """Deterministic, refetch-stable id from a natural key (survives reordering).
    Assigned before cleaning/corpus/indexing so citations never drift (AT-009)."""
    key = "|".join("" if p is None else str(p).strip().lower() for p in parts)
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:16]


# Inventory used by tests + the build report. Keep in sync with the rules above.
KNOWN_ERRORS = [
    {"id": "R1", "field": "team", "class": "patch", "desc": "placeholder team 'TDF <year> ***'"},
    {"id": "R2", "field": "result_type", "class": "exclude", "desc": "numeric/garbage ResultType (column shift)"},
    {"id": "R3", "field": "total_seconds", "class": "exclude", "desc": "'no-results' non-finisher with 0 seconds"},
    {"id": "R4", "field": "winner", "class": "patch", "desc": "stage winner cell embeds team in parens"},
    {"id": "R5", "field": "jersey", "class": "surface", "desc": "empty jersey before introduction year / DNF"},
]
