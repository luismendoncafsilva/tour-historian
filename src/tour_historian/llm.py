"""Small helpers around the Anthropic SDK shared by router / sql / rag."""

from __future__ import annotations


def text_of(msg) -> str:
    """Concatenate text blocks, skipping thinking/tool blocks."""
    return "".join(
        b.text for b in msg.content if getattr(b, "type", None) == "text"
    ).strip()


def strip_fences(text: str) -> str:
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
    return text.strip()
