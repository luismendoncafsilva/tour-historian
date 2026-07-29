"""Shared text/number normalization used by the guard, the SQL tool and retrieval."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens (BM25 indexing and querying use the same one)."""
    return _TOKEN.findall(text.lower())


def gender_label(gender: str) -> str:
    return "women" if gender.upper() == "W" else "men"


def format_number(value: float) -> str:
    """Canonical string for a numeric value: integral values lose the '.0'."""
    return str(int(value)) if float(value).is_integer() else str(value)


def to_seconds(token: str) -> str | None:
    """H:MM:SS or M:SS -> integer seconds string; else None."""
    if ":" not in token:
        return None
    try:
        nums = [int(p) for p in token.split(":")]
    except ValueError:
        return None
    secs = 0
    for n in nums:
        secs = secs * 60 + n
    return str(secs)


def normalize_number(token: str) -> str:
    """Canonical numeric string: times -> seconds, strip separators/ordinals."""
    token = token.strip().rstrip("stndrh")  # 3rd, 1st, 8s
    as_secs = to_seconds(token)
    if as_secs is not None:
        return as_secs
    cleaned = token.replace(",", "").replace("'", "").replace(" ", "").removesuffix(".0")
    try:
        return format_number(float(cleaned))
    except ValueError:
        return cleaned
