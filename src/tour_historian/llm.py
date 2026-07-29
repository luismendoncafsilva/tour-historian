"""Small helpers around the Anthropic SDK shared by router / sql / rag."""

from __future__ import annotations

from .config import load_config


def text_of(msg) -> str:
    """Concatenate text blocks, skipping thinking/tool blocks."""
    return "".join(
        b.text for b in msg.content if getattr(b, "type", None) == "text"
    ).strip()


def strip_fences(text: str) -> str:
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
    return text.strip()


def complete(model: str, system: str, user: str, max_tokens: int,
             strip_code_fences: bool = True) -> str:
    """Single-turn completion -> plain text (code fences stripped by default)."""
    import anthropic

    client = anthropic.Anthropic(api_key=load_config().anthropic_api_key)
    msg = client.messages.create(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": user}],
    )
    text = text_of(msg)
    return strip_fences(text) if strip_code_fences else text
