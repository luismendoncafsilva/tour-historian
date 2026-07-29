"""Local FastAPI service + minimal chat UI.

The UI surfaces the route taken, row citations, the caveat, and the "why I
can/can't answer" reason — trust is the product, so it must be visible (T14).
Failures are surfaced the same way: an expected error (missing key, unbuilt
index, LLM outage) becomes a typed JSON error with an actionable message, and an
unexpected one is logged with its traceback instead of vanishing into a bare 500.
Run: python -m uvicorn src.tour_historian.app:app --port 8000
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from .answer import answer
from .errors import (
    DatabaseNotBuiltError,
    IndexNotBuiltError,
    LLMError,
    MissingApiKeyError,
    SqlGenerationError,
    SqlTimeoutError,
    TourHistorianError,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Tour Historian")
_UI = Path(__file__).resolve().parents[2] / "ui" / "index.html"

# Setup problems are the operator's to fix (500); LLM/query problems are transient
# and worth retrying (503).
_STATUS = {
    MissingApiKeyError: 500,
    DatabaseNotBuiltError: 500,
    IndexNotBuiltError: 500,
    LLMError: 503,
    SqlGenerationError: 503,
    SqlTimeoutError: 503,
}


class Ask(BaseModel):
    question: str


@app.exception_handler(TourHistorianError)
def _handle_known_error(request: Request, exc: TourHistorianError) -> JSONResponse:
    status = next((s for cls, s in _STATUS.items() if isinstance(exc, cls)), 500)
    logger.error("%s on %s: %s", type(exc).__name__, request.url.path, exc)
    return JSONResponse(
        status_code=status,
        content={"error": type(exc).__name__, "detail": str(exc)},
    )


@app.post("/ask")
def ask(body: Ask) -> dict:
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question must not be empty")
    try:
        return asdict(answer(question))
    except TourHistorianError:
        raise
    except Exception:
        logger.exception("unhandled error answering %r", question)
        raise HTTPException(
            status_code=500, detail="internal error while answering — see server logs"
        ) from None


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    try:
        return _UI.read_text(encoding="utf-8")
    except OSError as e:
        logger.error("cannot read UI template %s: %s", _UI, e)
        raise HTTPException(status_code=500, detail=f"UI template missing at {_UI}") from e
