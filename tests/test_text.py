"""Shared normalization helpers used by the guard, the SQL tool and retrieval."""

from tour_historian.text import (
    format_number,
    gender_label,
    normalize_number,
    to_seconds,
    tokenize,
)


def test_format_number_drops_trailing_zero_decimal():
    assert format_number(3285.0) == "3285"
    assert format_number(17.2) == "17.2"


def test_to_seconds_handles_both_clock_formats():
    assert to_seconds("0:08") == "8"
    assert to_seconds("2:03:04") == "7384"
    assert to_seconds("8") is None


def test_normalize_number_strips_separators_and_ordinals():
    assert normalize_number("3,285") == "3285"
    assert normalize_number("3rd") == "3"
    assert normalize_number("0:08") == "8"


def test_tokenize_is_lowercase_alphanumeric():
    assert tokenize("1989 Tour — LeMond!") == ["1989", "tour", "lemond"]


def test_gender_label():
    assert gender_label("W") == "women"
    assert gender_label("M") == "men"
