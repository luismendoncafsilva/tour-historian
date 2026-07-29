---
name: testing-tour-historian
description: How to set up and end-to-end test the Tour Historian app (pytest suite, DuckDB build, chroma index, FastAPI chat UI on :8000).
---

# Testing Tour Historian

## Python version
The system default may be Python 3.10, but the repo needs 3.11+ (`data/build_db.py` uses newer f-string
syntax). Create a venv with `uv venv -p 3.12` at the repo root. The venv created by `uv` has **no pip**;
install into it with `uv pip install -p .venv/bin/python <pkgs>`.

## Setup order
1. `uv pip install -p .venv/bin/python -r requirements.txt` (plus `uvicorn`, which is required by
   `make serve` but may be missing from requirements).
2. `.venv/bin/python -m data.build_db` → `data/tour.duckdb` (needs `data/raw` CSVs).
3. RAG path only: `uv pip install -p .venv/bin/python chromadb sentence-transformers` then
   `.venv/bin/python -m src.tour_historian.index` (downloads BAAI/bge models, ~few minutes,
   indexes ~6400 chunks into `data/chroma`).

## Test suite
`.venv/bin/python -m pytest -q` and `make cov`. The suite is fully offline and fakes
anthropic/chromadb/sentence_transformers, so verify that claim with:
`unshare -rn env -u ANTHROPIC_API_KEY .venv/bin/python -m pytest -q`
(`unshare -rn` gives a loopback-only network namespace — a good generic offline-proof trick).

## Running the app
`.venv/bin/python -m uvicorn src.tour_historian.app:app --port 8000`, UI at http://localhost:8000.
Start it via the exec tool with a long/zero timeout so it stays in a persistent background shell;
backgrounding with `nohup ... &` inside a one-shot exec call gets killed when the call returns.

## API key
`ANTHROPIC_API_KEY` is required for the `sql`, `rag`, and `clarify` routes (router + text-to-SQL +
narration are all LLM calls). Bind it via the exec tool `env` param
(`{"ANTHROPIC_API_KEY": "secret:session:ANTHROPIC_API_KEY"}`) — `config.py` also reads `.env` via
python-dotenv, but prefer env binding over writing the secret to disk.

Routes that work with NO key: causal/"why ..." and jersey-before-it-existed questions, which
`guardrails.check_answerable` refuses deterministically before any LLM call. Use one of those to prove
the UI end-to-end when no key is available.

## Known trap: model ids in config.yaml
`config.yaml` `models.llm_sql` / `models.llm_narrate` may be set to a non-existent id (e.g.
`claude-sonnet-5`). The Anthropic API answers such ids with a misleading **529 `overloaded_error`**
(not a 404), and the UI shows only
`error: SyntaxError: Unexpected token 'I', "Internal S"...` because `/ask` returns a bare 500 and the
frontend JSON-parses it. If SQL/RAG questions fail, first probe the configured model ids directly with
the SDK and compare against a known-good id (e.g. `claude-sonnet-4-5-20250929`,
`claude-haiku-4-5-20251001`) before assuming transient load. A temporary `config.yaml` model override is
a valid testing workaround — revert it afterwards.

## What the UI should surface
Each answer card shows a route badge (`sql` blue / `rag` purple / `clarify` amber / `refuse` red),
the answer text, an optional cross-era caveat, `why: <reason>`, `cites rows: <row ids>`, and for SQL
the generated `SELECT`. Good assertion targets: badge class, `why` string
(`answered from SQL over riders/stages`, `narrated from retrieved chunks, grounded`,
`answerability taxonomy`), and non-empty citations.

## Devin Secrets Needed
- `ANTHROPIC_API_KEY` — required for the sql/rag/clarify routes.
