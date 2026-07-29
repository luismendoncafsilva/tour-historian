"""Anthropic response helpers (llm.py)."""

from fakes import FakeMessage, TextBlock, ThinkingBlock

from tour_historian.llm import strip_fences, text_of


def test_text_of_concatenates_text_blocks_only():
    msg = FakeMessage([ThinkingBlock(), TextBlock("SELECT 1"), TextBlock(" FROM riders  ")])
    assert text_of(msg) == "SELECT 1 FROM riders"


def test_text_of_empty_content():
    assert text_of(FakeMessage([])) == ""


def test_strip_fences_removes_language_tag_and_backticks():
    assert strip_fences("```sql\nSELECT 1\n```") == "SELECT 1"


def test_strip_fences_bare_fence():
    assert strip_fences('```\n{"route": "sql"}\n```') == '{"route": "sql"}'


def test_strip_fences_leaves_unfenced_text():
    assert strip_fences("  SELECT 1  ") == "SELECT 1"
