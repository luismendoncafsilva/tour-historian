"""Thin Langfuse tracing layer (eng-review decision 9).

Tracing ONLY — never evals; the gold-set harness is the sole source of the grounding
metric. Zero-cost no-op when LANGFUSE_* keys are absent, so tests and keyless runs
behave identically. Add LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY to .env to enable.
"""

from __future__ import annotations

import os
from typing import Callable


def _resolve_observe() -> Callable | None:
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return None
    try:  # langfuse v3
        from langfuse import observe
        return observe
    except ImportError:
        try:  # langfuse v2
            from langfuse.decorators import observe
            return observe
        except ImportError:
            return None


_OBSERVE = _resolve_observe()


def traced(name: str) -> Callable:
    """Decorator: a Langfuse span when configured, the bare function otherwise."""
    def deco(fn: Callable) -> Callable:
        if _OBSERVE is None:
            return fn
        return _OBSERVE(name=name)(fn)
    return deco


def tracing_enabled() -> bool:
    return _OBSERVE is not None
