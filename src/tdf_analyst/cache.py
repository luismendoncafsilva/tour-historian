"""Model-response fixture cache.

Sampling parameters are removed on current Claude models, so determinism comes from
caching instead: every (model, prompt) pair's response is stored as a JSON fixture in
eval/fixtures/ (committed to git). Reruns — including CI and tests — hit the cache and
never touch the API, which makes the grounding eval reproducible.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .data import REPO_ROOT

FIXTURES_DIR = REPO_ROOT / "eval" / "fixtures"


def _key(model: str, system: str, user: str) -> str:
    payload = json.dumps({"model": model, "system": system, "user": user}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def get(model: str, system: str, user: str) -> str | None:
    path = FIXTURES_DIR / f"{_key(model, system, user)}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["response_text"]


def put(model: str, system: str, user: str, response_text: str) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / f"{_key(model, system, user)}.json"
    path.write_text(
        json.dumps({"model": model, "response_text": response_text}, indent=2),
        encoding="utf-8",
    )
