"""Deterministic sentence checks against keyed facts.

Machine-verifiable claims (who won, numeric margins, distances) are checked with rules,
not an LLM — exact, free, and testable. The design rule is CONSERVATIVE: a rule fires
only when it is confident; anything ambiguous returns None and defers to the LLM judge.
A wrong deterministic verdict is worse than no verdict.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .schemas import ClaimLabel, Fact, Stage


def _norm(text: str) -> str:
    """Lowercase + strip accents so 'Pogačar' matches 'pogacar'."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


class RuleVerdict:
    """A deterministic verdict: label + the fact it's grounded in + why."""

    def __init__(self, label: ClaimLabel, fact: Fact, rationale: str):
        self.label = label
        self.fact = fact
        self.rationale = rationale


_WIN_WORDS = re.compile(r"\b(won|winner|victory|victorious)\b", re.IGNORECASE)
#: "won the GC / overall / general classification" is a DIFFERENT fact (gc_leader_after_stage)
#: than "won the stage" (stage_winner) — defer rather than check the wrong fact.
_GC_WIN_CONTEXT = re.compile(r"\b(general classification|overall|\bgc\b)\b", re.IGNORECASE)


def _riders_in(sentence_norm: str, stage: Stage) -> list[str]:
    """Start-list riders mentioned in the sentence (full or last name)."""
    found = []
    for rider in stage.start_list:
        full = _norm(rider)
        last = full.split()[-1]
        if full in sentence_norm or re.search(rf"\b{re.escape(last)}\b", sentence_norm):
            found.append(rider)
    return found


def check_winner(sentence: str, stage: Stage) -> Optional[RuleVerdict]:
    """Fires on '<rider> won ...' or '... won by <rider>' patterns only.

    Defers on 'won the GC/overall' — that's a different fact than the stage winner.
    """
    fact = stage.fact("stage_winner")
    if fact is None or not _WIN_WORDS.search(sentence):
        return None
    if _GC_WIN_CONTEXT.search(sentence):
        return None

    s = _norm(sentence)
    riders = _riders_in(s, stage)
    if not riders:
        return None

    # Identify the claimed winner: the rider mentioned BEFORE the win word
    # ("X won ..."), or after "won by" (passive). Anything else: defer.
    win_match = _WIN_WORDS.search(s)
    claimed: Optional[str] = None
    if re.search(r"\bwon by\b", s):
        after = s[win_match.end():]
        post = [r for r in riders if _norm(r).split()[-1] in after]
        claimed = post[0] if len(post) == 1 else None
    else:
        before = s[: win_match.start()]
        pre = [r for r in riders if _norm(r).split()[-1] in before]
        claimed = pre[0] if len(pre) == 1 else None
    if claimed is None:
        return None

    actual = fact.value
    if _norm(claimed) == _norm(actual):
        return RuleVerdict(ClaimLabel.DIRECTLY_SUPPORTED, fact,
                           f"Winner claim matches fact '{fact.key}' = {actual}.")
    return RuleVerdict(ClaimLabel.CONTRADICTED, fact,
                       f"Sentence claims {claimed} won; fact '{fact.key}' says {actual}.")


_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")

#: A number near "km" describing a FRAGMENT ("final 3 km", "10 km remaining") or a NAMED
#: RULE ("the 3-kilometre rule") is not a claim about the stage's total distance —
#: defer rather than misread it as one.
_KM_FRAGMENT = re.compile(r"\b(remaining|to go|final|last|rule)\b", re.IGNORECASE)

#: Interpretive/hedging language means the sentence does MORE than restate a number —
#: it draws a conclusion from it. A bare numeric match must not own a sentence like that;
#: defer to the judge, which can weigh the interpretive claim on its own merits.
_INTERPRETIVE_HEDGE = re.compile(
    r"\b(suggests?|shows?|reveals?|signals?|points? to|means?|not yet|indicates?)\b",
    re.IGNORECASE,
)

#: (keyword that must appear, unit hint, fact key, extra exclusion or None) — checked in order.
_NUMERIC_RULES = [
    (re.compile(r"\bmargin\b", re.I), re.compile(r"\bseconds?\b", re.I),
     "winning_margin_over_second_s", None),
    (re.compile(r"\b(overall|general classification|gc)\b", re.I), re.compile(r"\bseconds?\b", re.I),
     "gc_gap_leader_to_second_s", None),
    (re.compile(r"\b(km|kilomet)", re.I), None, "distance_km", _KM_FRAGMENT),
]


def check_numeric(sentence: str, stage: Stage) -> Optional[RuleVerdict]:
    """Fires when a number appears next to an unambiguous keyword (margin/GC/km)."""
    numbers = [n.replace(",", ".") for n in _NUMBER.findall(sentence)]
    if not numbers:
        return None
    if _INTERPRETIVE_HEDGE.search(sentence):
        return None  # sentence draws a conclusion, not a bare restatement — defer

    for keyword, unit, fact_key, exclude in _NUMERIC_RULES:
        if not keyword.search(sentence):
            continue
        if unit is not None and not unit.search(sentence):
            continue
        if exclude is not None and exclude.search(sentence):
            continue
        fact = stage.fact(fact_key)
        if fact is None:
            return None
        try:
            expected = float(fact.value)
        except ValueError:
            return None
        stated = [float(n) for n in numbers]
        if expected in stated:
            return RuleVerdict(ClaimLabel.DIRECTLY_SUPPORTED, fact,
                               f"Stated value {expected:g} matches fact '{fact.key}'.")
        if len(stated) == 1:
            return RuleVerdict(ClaimLabel.CONTRADICTED, fact,
                               f"Sentence states {stated[0]:g}; fact '{fact.key}' is {expected:g}.")
        return None  # several numbers, none matching cleanly: defer to judge
    return None


ALL_RULES = (check_winner, check_numeric)


def check_sentence(sentence: str, stage: Stage) -> Optional[RuleVerdict]:
    """Run all deterministic rules; first confident verdict wins, else None (defer)."""
    for rule in ALL_RULES:
        verdict = rule(sentence, stage)
        if verdict is not None:
            return verdict
    return None
