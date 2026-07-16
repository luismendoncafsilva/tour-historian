"""Field-bound groundedness + answerability taxonomy."""

from tour_historian import guardrails as g
from tour_historian.facts import Field

FIELDS = {
    "e1989M.margin_seconds": Field(8, "seconds", "winning_margin"),
    "e1989M.distance_km": Field(3285, "km", "distance"),
}
FREE = {"1989"}


def test_false_positive_distance_as_seconds_is_rejected():
    # 2428 is a real distance elsewhere; stated as a cited margin it must NOT pass.
    assert g.grounded("Won by 2428 seconds [e1989M.margin_seconds].", FIELDS, FREE) is False


def test_correct_cited_number_passes():
    assert g.grounded("Won by 8 seconds [e1989M.margin_seconds].", FIELDS, FREE) is True


def test_uncited_filter_constant_year_passes():
    assert g.grounded("In 1989 the margin was 8 seconds [e1989M.margin_seconds].",
                      FIELDS, FREE) is True


def test_uncited_hallucinated_number_fails():
    assert g.grounded("The margin was 8 seconds [e1989M.margin_seconds] and 42 crashes.",
                      FIELDS, FREE) is False


def test_time_format_normalization():
    # "0:08" should normalize to 8 seconds and match the field value 8.
    assert g.grounded("Margin 0:08 [e1989M.margin_seconds].", FIELDS, FREE) is True


def test_causal_question_refused():
    assert g.check_answerable("why did Fignon lose in 1989?") is not None
    assert g.check_answerable("what caused the crash?") is not None


def test_factual_question_not_refused():
    assert g.check_answerable("who won the 1989 Tour de France?") is None


def test_cross_era_superlative_gets_caveat():
    assert g.cross_era_caveat("most dominant rider ever?") is not None
    assert g.cross_era_caveat("who won in 1989?") is None
