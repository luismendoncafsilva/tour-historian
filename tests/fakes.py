"""Fake Anthropic client + message blocks, so the LLM-calling modules are testable
offline (no API key, no network)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ThinkingBlock:
    thinking: str = ""
    type: str = "thinking"


@dataclass
class FakeMessage:
    content: list


class FakeMessages:
    def __init__(self, replies: list[str], calls: list[dict]):
        self._replies = list(replies)
        self.calls = calls

    def create(self, **kwargs) -> FakeMessage:
        self.calls.append(kwargs)
        reply = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        return FakeMessage([ThinkingBlock(), TextBlock(reply)])


class FakeAnthropic:
    """Instantiated as anthropic.Anthropic(api_key=...); returns canned text. All
    instances share one reply queue, since each call site builds its own client."""

    shared: FakeMessages

    def __init__(self, api_key=None):
        self.api_key = api_key
        self.messages = self.shared


def install_fake_anthropic(monkeypatch, replies: list[str]) -> list[dict]:
    """Patch anthropic.Anthropic to a fake returning `replies` in order (the last
    reply repeats). Returns the list that records the create() kwargs."""
    import anthropic

    calls: list[dict] = []

    class _Client(FakeAnthropic):
        shared = FakeMessages(replies, calls)

    monkeypatch.setattr(anthropic, "Anthropic", _Client)
    return calls
