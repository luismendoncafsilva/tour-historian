"""Groundedness (Pattern 5, hardened) + answerability taxonomy + cross-era policy.

grounded() binds each number in the answer to a specific cited field and checks
value + unit/role — set-membership was broken (a distance could pass as a time).
The answerability taxonomy refuses causal/"why" questions (the data has no
causality) and jersey questions before a jersey existed. Cross-era superlatives
are caveated or refused.
"""

from __future__ import annotations

import re

from .config import load_config
from .facts import Field
from .text import normalize_number

_NUM = re.compile(r"\d[\d,.':]*\d|\d")
# "8 seconds [e1989M.margin_seconds]" -> ("8", "e1989M.margin_seconds")
_CITED = re.compile(r"([\d,.':]+)\s*(?:[A-Za-z%]+\s*)?\[([A-Za-z0-9_.]+)\]")


def _norm_field(f: Field) -> str:
    return normalize_number(str(f.value))


def _strip_citations(text: str) -> str:
    return _CITED.sub(" ", text)


def uncited_numbers(text: str) -> set[str]:
    """Every number in `text` that is not attached to a [citation] tag."""
    return set(_NUM.findall(_strip_citations(text)))


def grounded(answer_text: str, fields: dict[str, Field],
             free_numbers: set[str]) -> bool:
    """Each cited number must match its field's value; each uncited number must be
    an allowed free number (SQL filter constant or declared COUNT/SUM/RANK result)."""
    for raw, cid in _CITED.findall(answer_text):
        f = fields.get(cid)
        if f is None or normalize_number(raw) != _norm_field(f):
            return False
    free = {normalize_number(n) for n in free_numbers}
    for m in uncited_numbers(answer_text):
        if normalize_number(m) not in free:
            return False
    return True


# ---- Answerability taxonomy -------------------------------------------------

_CAUSAL = re.compile(
    r"\b(why|because|due to|reason|caused|thanks to|how did .+ (?:win|lose|beat)|"
    r"what (?:made|caused))\b", re.IGNORECASE)
# Topics with NO column in the data. Leading \b only (no trailing) so stems match
# suffixes: "tactic"->tactics, "injur"->injury, "aggress"->aggressive. Deliberately
# excludes "climb"/"mountain" — those are answerable via the polka-dot (mountains) jersey.
_UNSUPPORTED_TOPICS = re.compile(
    r"\b(crash|weather|temperature|doping|scandal|tactic|attack|injur|strateg|"
    r"morale|rivalry|aggress|bike|equipment|nutrition|gradient|steep|coach|helmet)",
    re.IGNORECASE)


class Refusal(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def check_answerable(question: str) -> str | None:
    """Return a refusal reason if the question is out of the data's scope, else None."""
    if _CAUSAL.search(question):
        return ("The data is final standings and stage results only — it has no "
                "causal information, so I can't say *why* something happened.")
    if _UNSUPPORTED_TOPICS.search(question):
        return ("The dataset has no information on tactics, crashes, weather, or "
                "doping — only results. I can't answer that.")
    return None


# ---- Cross-era policy -------------------------------------------------------

_SUPERLATIVE = re.compile(
    r"\b(most|best|greatest|biggest|largest|smallest|fastest|dominant|ever|"
    r"of all time|all[- ]time|record)\b", re.IGNORECASE)


def cross_era_caveat(question: str) -> str | None:
    """Superlatives spanning eras get an explicit caveat (Decision OV2)."""
    if not _SUPERLATIVE.search(question):
        return None
    breaks = load_config().era_breaks
    return ("Note: Tour formats changed across 122 years (stage counts, distances, "
            f"timing, war gaps around {breaks}, women's editions from 2022), so "
            "cross-era superlatives are not strictly comparable.")
