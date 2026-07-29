"""Numeric normalization + refusal/caveat edge cases in the groundedness gate."""

import pytest

from tour_historian import guardrails as g
from tour_historian.facts import Field
from tour_historian.text import normalize_number, to_seconds


@pytest.mark.parametrize("token,expected", [
    ("8s", "8"),              # trailing unit letters stripped
    ("12.5", "12.5"),         # non-integral values keep their decimal
    ("2:11:41", "7901"),      # H:MM:SS
    ("87'30", "8730"),        # apostrophe separator stripped
])
def test_normalize_number_edge_tokens(token, expected):
    assert normalize_number(token) == expected


def test_normalize_number_leaves_non_numeric_tokens_alone():
    assert normalize_number("abc") == "abc"


def test_to_seconds_rejects_non_integer_clock_parts():
    assert to_seconds("1:aa") is None


def test_uncited_numbers_ignores_numbers_inside_citation_tags():
    text = "In 1989 the margin was 8 seconds [e1989M.margin_seconds]."
    assert g.uncited_numbers(text) == {"1989"}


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
