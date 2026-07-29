"""Local FastAPI service + minimal chat UI.

The UI surfaces the route taken, row citations, the caveat, and the "why I
can/can't answer" reason — trust is the product, so it must be visible (T14).
Run: python -m uvicorn src.tour_historian.app:app --port 8000
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .answer import Answer, answer

app = FastAPI(title="Tour Historian")
_UI = Path(__file__).resolve().parents[2] / "ui" / "index.html"


class Ask(BaseModel):
    question: str


@app.post("/ask")
def ask(body: Ask) -> dict:
    """Upstream failures (model id, API outage, timeouts) are reported as an `error`
    route rather than a bare 500, so the UI shows the cause instead of failing to
    parse the response body."""
    try:
        return asdict(answer(body.question))
    except Exception as e:  # noqa: BLE001 - surface any failure to the UI verbatim
        return asdict(Answer(
            f"The service couldn't answer that: {type(e).__name__}: {e}",
            "error", why="upstream failure, not a data limitation"))


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return _UI.read_text(encoding="utf-8")
