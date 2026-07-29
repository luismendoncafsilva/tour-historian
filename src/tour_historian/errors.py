"""Typed error hierarchy.

Every failure the user can hit (missing key, unbuilt DB/index, LLM outage, unsafe
or invalid SQL) raises one of these with an actionable message, so nothing is
swallowed into a generic 500 or a silent fallback answer.
"""

from __future__ import annotations


class TourHistorianError(Exception):
    """Base class for all expected, actionable failures."""


class ConfigError(TourHistorianError):
    """config.yaml missing, unreadable, or invalid."""


class MissingApiKeyError(ConfigError):
    """ANTHROPIC_API_KEY is not set."""


class DatabaseNotBuiltError(TourHistorianError):
    """The DuckDB file is missing or unopenable — run `make build`."""


class IndexNotBuiltError(TourHistorianError):
    """The Chroma collection / BM25 pickle is missing — run `make index`."""


class LLMError(TourHistorianError):
    """The Anthropic call failed (network, auth, rate limit, bad response)."""


class SqlGenerationError(TourHistorianError):
    """No safe, executable query could be produced for the question."""


class SqlTimeoutError(TourHistorianError):
    """A generated query exceeded config.sql.statement_timeout_s."""
