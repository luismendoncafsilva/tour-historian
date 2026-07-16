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

from .answer import answer

app = FastAPI(title="Tour Historian")
_UI = Path(__file__).resolve().parents[2] / "ui" / "index.html"


class Ask(BaseModel):
    question: str


@app.post("/ask")
def ask(body: Ask) -> dict:
    return asdict(answer(body.question))


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return _UI.read_text(encoding="utf-8")
