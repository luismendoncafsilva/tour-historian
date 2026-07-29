"""Numeric normalization + refusal/caveat edge cases in guardrails.py."""

import pytest

from tour_historian import guardrails as g
from tour_historian.facts import Field


@pytest.mark.parametrize("token,expected", [
    ("8", "8"),
    ("8s", "8"),
    ("3rd", "3"),
    ("3,285", "3285"),
    ("3285.0", "3285"),
    ("12.5", "12.5"),
    ("2:11:41", "7901"),      # H:MM:SS
    ("0:08", "8"),            # M:SS
    ("87'30", "8730"),        # apostrophe separator stripped
])
def test_norm(token, expected):
    assert g._norm(token) == expected


def test_norm_leaves_non_numeric_tokens_alone():
    assert g._norm("abc") == "abc"


@pytest.mark.parametrize("token", ["8", "1:aa"])
def test_to_seconds_returns_none_for_non_times(token):
    assert g._to_seconds(token) is None


def test_grounded_rejects_unknown_citation_id():
    assert g.grounded("8 seconds [e1989M.nope].", {}, set()) is False


def test_grounded_accepts_text_without_numbers():
    assert g.grounded("Won by Greg LeMond.", {}, set()) is True


def test_grounded_matches_time_formatted_field_value():
    fields = {"e1989M.total_seconds": Field(7901, "seconds", "total_time")}
    assert g.grounded("Rode it in 2:11:41 [e1989M.total_seconds].", fields, set()) is True


def test_refusal_exception_carries_reason():
    err = g.Refusal("no causal data")
    assert err.reason == "no causal data" and str(err) == "no causal data"


@pytest.mark.parametrize("question", [
    "how did LeMond win the 1989 Tour?",
    "was the weather bad in 1989?",
    "what about doping in the 1998 Tour?",
    "which tactics did Merckx use?",
    "did anyone get injured?",
])
def test_out_of_scope_questions_refused(question):
    assert g.check_answerable(question) is not None


def test_mountains_questions_are_answerable():
    # polka-dot jersey questions must not be swept up by the topic filter.
    assert g.check_answerable("who won the mountains classification in 1989?") is None
