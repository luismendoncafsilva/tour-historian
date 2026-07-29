"""Local FastAPI service + minimal chat UI.

The UI surfaces the route taken, row citations, the caveat, and the "why I
can/can't answer" reason — trust is the product, so it must be visible (T14).
Run: python -m uvicorn src.tour_historian.app:app --port 8000

The endpoint is unauthenticated by design (local-only), so the question is
length-bounded and requests are rate-limited: every /ask spends paid LLM calls.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator

from .answer import Answer, answer

app = FastAPI(title="Tour Historian")
_UI = Path(__file__).resolve().parents[2] / "ui" / "index.html"

MAX_QUESTION_CHARS = 500
RATE_LIMIT_REQUESTS = 20
RATE_LIMIT_WINDOW_S = 60.0

_hits: dict[str, deque[float]] = {}
_hits_lock = Lock()


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be blank")
        return v


def _rate_limit(client: str) -> None:
    """Fixed-window-per-client throttle; one process, so an in-memory log suffices."""
    now = time.monotonic()
    with _hits_lock:
        for other in [c for c, lg in _hits.items()
                      if c != client and (not lg or now - lg[-1] > RATE_LIMIT_WINDOW_S)]:
            del _hits[other]  # bound the map so spoofed client keys can't grow it
        log = _hits.setdefault(client, deque())
        while log and now - log[0] > RATE_LIMIT_WINDOW_S:
            log.popleft()
        if len(log) >= RATE_LIMIT_REQUESTS:
            raise HTTPException(status_code=429, detail="Too many questions — slow down.")
        log.append(now)


@app.post("/ask")
def ask(body: Ask, request: Request) -> dict:
    """Upstream failures (model id, API outage, timeouts) are reported as an `error`
    route rather than a bare 500, so the UI shows the cause instead of failing to
    parse the response body."""
    _rate_limit(request.client.host if request.client else "unknown")
    try:
        return asdict(answer(body.question))
    except Exception as e:  # noqa: BLE001 - surface any failure to the UI verbatim
        return asdict(Answer(
            f"The service couldn't answer that: {type(e).__name__}: {e}",
            "error", why="upstream failure, not a data limitation"))


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return _UI.read_text(encoding="utf-8")
