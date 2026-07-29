"""Typed configuration loaded from config.yaml, with .env for secrets."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import find_dotenv, load_dotenv
from pydantic import BaseModel, ValidationError

from .errors import ConfigError, MissingApiKeyError

load_dotenv(find_dotenv(usecwd=True))

_ROOT = Path(__file__).resolve().parents[2]


class Models(BaseModel):
    embedding: str
    reranker: str
    llm_router: str
    llm_sql: str
    llm_narrate: str


class Retrieval(BaseModel):
    top_k: int = 10
    rrf_k: int = 60
    candidate_multiplier: int = 3


class Entity(BaseModel):
    fuzzy_threshold: float = 0.85


class Sql(BaseModel):
    statement_timeout_s: float = 5.0
    strict_functions: bool = False
    allowed_tables: list[str] = ["riders", "stages"]


class EvalThresholds(BaseModel):
    sql_accuracy: float
    groundedness: float
    routing_accuracy: float
    recall_at_10: float
    refusal_rate: float


class Config(BaseModel):
    db_path: str
    chroma_path: str
    raw_dir: str
    models: Models
    retrieval: Retrieval
    entity: Entity
    sql: Sql
    jersey_intro: dict[str, int]
    era_breaks: list[int]
    eval_thresholds: EvalThresholds

    def path(self, key: str) -> Path:
        """Resolve a path-valued key against the repo root."""
        return _ROOT / getattr(self, key)

    @property
    def anthropic_api_key(self) -> str | None:
        return os.environ.get("ANTHROPIC_API_KEY")

    def require_anthropic_api_key(self) -> str:
        """A missing key must fail here, not as an opaque SDK error mid-request."""
        key = self.anthropic_api_key
        if not key:
            raise MissingApiKeyError(
                "ANTHROPIC_API_KEY is not set — put it in .env at the repo root "
                "or export it before starting the service."
            )
        return key


@lru_cache(maxsize=1)
def load_config(path: str | None = None) -> Config:
    cfg_path = Path(path) if path else _ROOT / "config.yaml"
    try:
        raw = cfg_path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"cannot read config file {cfg_path}: {e}") from e
    try:
        data: Any = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise ConfigError(f"{cfg_path} is not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{cfg_path} must contain a YAML mapping, got {type(data).__name__}")
    try:
        return Config(**data)
    except ValidationError as e:
        raise ConfigError(f"{cfg_path} is missing or has invalid keys: {e}") from e
