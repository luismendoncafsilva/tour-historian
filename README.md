# Tour Historian

Local, **grounded** natural-language Q&A over 122 years of Tour de France data (men 1903–2025,
women 2022–2025). Ask questions in plain English; every fact traces to a source row, and questions
the data can't answer are **refused, not invented**.

```
Q: What was the smallest winning margin in any men's Tour, and the year?
A: 1989 — 8 seconds.                          [route: sql · cites rows · era caveat]

Q: Tell me the story of the 1989 Tour.
A: Won by Greg LeMond (ADR-Agrigel-Bottecchia) by a winning margin of 8 seconds
   [e1989M.margin_seconds], over 3285 km [e1989M.distance_km]…   [route: rag · grounded]

Q: Why did Fignon lose in 1989?
A: The data is final standings and stage results only — it has no causal information.   [refused]
```

## Why it's different

The point isn't "I built a RAG." It's that the system treats a non-deterministic model like a
professional does — **eval-first, guarded, and grounded**:

- **SQL is the sole authority for facts.** Factual/aggregate questions run guarded, read-only
  DuckDB text-to-SQL. The narrative half never invents a number.
- **RAG is recap, not authority.** Story questions retrieve a *deterministically generated* corpus
  (Chroma + BM25 + a local cross-encoder reranker) and narrate it. Because the CSVs contain no
  causality, "why" questions are refused rather than fabricated.
- **Groundedness is field-bound.** Every figure in an answer must resolve to a specific cited
  field (value + unit + role) — so a distance can't slip through stated as a time.
- **Honest refusals.** Causal, out-of-scope (weather, doping, tactics), and out-of-domain
  questions are declined.

## Architecture

```
                        ┌──────────────┐
   question ───────────►│   ROUTER     │  sql | rag | clarify | refuse   (route shown in UI)
                        └──────┬───────┘
            factual/number     │      narrative recap / discovery
                     ┌─────────┴──────────┐
                     ▼                    ▼
             ┌───────────────┐    ┌──────────────────────┐
             │  SQL TOOL     │    │  RAG TOOL            │
             │  DuckDB,      │    │  Chroma + BM25       │
             │  allowlist    │    │  + local reranker    │
             │  guard, R/O   │    │  (recap only)        │
             └──────┬────────┘    └──────────┬───────────┘
                    │       ┌────────────────┘
                    ▼       ▼
             ┌──────────────────────────┐    ┌──────────────────────────┐
             │  FACTS MODULE            │◄───┤  DETERMINISTIC CORPUS     │
             │  (single source of facts)│    │  generated from facts     │
             └──────┬───────────────────┘    └──────────────────────────┘
                    ▼
             ┌──────────────────────────────────────────────┐
             │  GROUNDEDNESS (field-bound) + answerability   │
             │  + cross-era policy  → refuse or answer       │
             └──────┬───────────────────────────────────────┘
                    ▼
        grounded answer · row citations · route · why-can/can't-answer
```

## Quickstart

Requires Python **3.11 or 3.12** (ChromaDB's supported line — the base interpreter can be newer,
but run the RAG/index steps on 3.11/3.12) and an `ANTHROPIC_API_KEY`.

```bash
# 1. Install deps (use a 3.12 venv for the RAG stack)
python3.12 -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Fetch the source CSVs (thomascamminady/LeTourDataSet)
python data/fetch_data.py

# 3. Set your key
cp .env.example .env && $EDITOR .env   # ANTHROPIC_API_KEY=sk-ant-...

# 4. Build the DuckDB, build the retrieval index, run the evals
make build      # CSVs -> DuckDB (stable row IDs, cleaning rules)
make index      # deterministic corpus -> Chroma + BM25 (downloads local models)
make eval       # golden set, per-slice accuracy

# 5. Serve the local chat UI
make serve      # http://localhost:8000
```

## Results

`make eval` on a 56-question hand-verified golden set (SQL / narrative / ambiguous / adversarial):

| Metric | Result |
|---|---|
| SQL-slice accuracy | 100% (30/30) |
| Narrative | 100% (9/9) |
| Ambiguous → clarify | 100% (8/8) |
| Adversarial → refusal | 100% (9/9) |
| Routing accuracy | 100% |

44 pytest tests pass. (SQL generation is non-deterministic — the SQL slice can wobble a point
run-to-run on hard lookups; the golden set is the regression guard.)

## How it's built

| Layer | Choice |
|---|---|
| SQL store | **DuckDB** — single file, columnar, great at the aggregate queries this data invites |
| SQL guard | **sqlglot allowlist** — only `SELECT/UNION/…` roots over the `riders`/`stages` tables; no file functions. The table allowlist is the primary control. |
| Retrieval | **Chroma (dense) + BM25 (sparse) → RRF → local `bge-reranker` cross-encoder** |
| Corpus | Deterministically generated from a single **facts module** — SQL answers and narrated text can't disagree |
| LLM | Anthropic (fast model for routing, capable model for SQL-gen + narration) |
| Serving | **FastAPI** + a minimal chat UI that surfaces the route, citations, and refusal reason |

## Security posture

The service is **local-only and unauthenticated by design** — bind it to `127.0.0.1` (what
`make serve` does) and put auth in front of it before exposing it anywhere.

| Control | Where |
|---|---|
| SQL guard | `tools/sql.py` — allowlisted roots + `riders`/`stages` only, banned file/env/dynamic-SQL functions, one statement, no qualified names; query must read an allowlisted table |
| Engine hardening | `db.py` — read-only connection, `enable_external_access=false`, no extension autoload/install; 5s watchdog interrupt |
| Input bounds | `app.py` — `/ask` questions are non-blank and ≤500 chars (LLM-cost and prompt-injection surface), 20 requests/minute per client |
| Error surfacing | `app.py` — pipeline failures come back as an `error` route with the exception text, deliberately: on a local single-user service debuggability beats hiding detail. Put a sanitizing layer in front before exposing the service |
| Index artifacts | `index.py` / `tools/rag.py` — chunks persist as JSON and BM25 is re-fitted at load, so a tampered index file cannot execute code (no `pickle`) |
| Secrets | `ANTHROPIC_API_KEY` from `.env`/env only, never committed or logged; `.env*` is git-ignored |

Known advisory: `chromadb` ≥1.0.0 has a pre-auth code-injection issue in its **server**
(`/api/v2/…/collections` with `trust_remote_code`), with no fixed release yet. This project uses
the embedded `PersistentClient` and never runs the Chroma server, so the vulnerable endpoint is
not exposed.

## Layout

```
data/            source CSVs + build_db.py (CSV -> DuckDB) + fetch_data.py
src/tour_historian/
  router.py      typed route decision (sql|rag|clarify|refuse)
  tools/sql.py   guarded text-to-SQL (allowlist)
  tools/rag.py   hybrid retrieve + rerank + grounded narrate
  facts.py       deterministic facts (the single source of truth)
  corpus.py      deterministic corpus generation
  guardrails.py  field-bound groundedness + answerability + cross-era policy
  app.py         FastAPI service
evals/           golden.jsonl (hand-verified) + run.py (per-slice scorer)
tests/           pytest suite (cleaning, facts, SQL guard, guardrails, entity, router, API)
ui/              minimal chat frontend
```

## Data

[thomascamminady/LeTourDataSet](https://github.com/thomascamminady/LeTourDataSet) — ~13,100 rows
across 4 CSVs (final GC standings and per-stage results). Small, structured, and scraped with known
errors, which is why cleaning rules and a field-bound groundedness gate matter.

## License

Code under the MIT License. Tour de France data belongs to its source project.
