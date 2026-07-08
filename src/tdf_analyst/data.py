"""Loaders for stage fixtures and the gold set."""

from __future__ import annotations

import json
from pathlib import Path

from .schemas import GoldClaim, Split, Stage

# repo root = two levels up from this file (src/tdf_analyst/data.py)
REPO_ROOT = Path(__file__).resolve().parents[2]
STAGES_DIR = REPO_ROOT / "data" / "stages"
GOLD_SET_PATH = REPO_ROOT / "eval" / "gold_set.jsonl"


def load_stage(stage_id: str) -> Stage:
    """Load a single stage fixture by id (e.g. 'tdf2024-s14')."""
    path = STAGES_DIR / f"{stage_id}.json"
    return Stage.model_validate_json(path.read_text(encoding="utf-8"))


def load_all_stages() -> dict[str, Stage]:
    return {p.stem: load_stage(p.stem) for p in sorted(STAGES_DIR.glob("*.json"))}


def load_gold_set(path: Path | None = None) -> list[GoldClaim]:
    """Load the gold set from JSONL (one GoldClaim per line)."""
    path = path or GOLD_SET_PATH
    claims: list[GoldClaim] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            claims.append(GoldClaim.model_validate_json(line))
    return claims


def gold_by_split(claims: list[GoldClaim], split: Split) -> list[GoldClaim]:
    return [c for c in claims if c.split == split]
