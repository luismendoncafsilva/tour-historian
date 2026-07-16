# Plan.md — Tour Historian

**An AI-native, hybrid (SQL + RAG) natural-language interface to 122 years of Tour de France data.**

The point of this project is not "I built a RAG." It is to demonstrate that I work with a
non-deterministic system the way a professional does: eval-first, measured, guarded, observable,
and shipped. Every phase below produces evidence of that, not just a feature.

---

## 1. Overview

| | |
|---|---|
| **Deliverable** | A deployed service that answers natural-language questions about the Tour de France (men 1903–2025, women 2022–2025), routing factual/aggregate questions to SQL and narrative/"story" questions to a grounded RAG layer. |
| **Also exposed as** | An MCP server, so any agent client (Claude, etc.) can use the same tools. |
| **Data source** | [thomascamminady/LeTourDataSet](https://github.com/thomascamminady/LeTourDataSet) — 4 CSVs. |
| **Portfolio goal** | One deep, legible system I can walk an interviewer through end-to-end. |
| **Non-goal** | Rebuilding the original data-viz dashboard, or over-engineering ~10k rows with Spark/lakehouse machinery. |

### The data (real schema)

- **Riders history** (~10,200 men + 467 women rows) — final GC standings per edition:
  `Rank, Rider, Team, Times, Gap, Year, Distance, TotalSeconds, GapSeconds`.
- **Stages history** (~2,400 men + 34 women rows) — per stage:
  `Year, Stages, Start, End, Winner of stage, Yellow/Green/Polka-dot/White jersey`.

Small, clean, numeric, and scraped (with known errors). This shape makes **text-to-SQL the
natural fit** and requires the **narrative corpus to be generated deterministically** from rows —
there are no source documents to retrieve over.

### Architecture at a glance

```
                    ┌──────────────┐
   user question ──►│    ROUTER    │  (explicit, testable decision)
                    └──────┬───────┘
              factual/agg  │  narrative/"story" / ambiguous
                   ┌───────┴────────┐
                   ▼                ▼
            ┌────────────┐   ┌──────────────┐
            │  SQL TOOL  │   │  RAG TOOL    │
            │ (DuckDB,   │   │ hybrid       │
            │  read-only)│   │ retrieve +   │
            └─────┬──────┘   │ rerank       │
                  │          └──────┬───────┘
                  ▼                 ▼
            ┌──────────────────────────────┐
            │  GROUNDEDNESS / FAITHFULNESS  │  (every number traces to a row)
            │  CHECK  +  graceful refusal   │
            └──────────────┬───────────────┘
                           ▼
                    grounded answer
                    (with row citations)

   everything traced: route taken · tool calls · tokens · latency · cost
```

---

## 2. Guiding principle

**Eval-driven development.** The evaluation harness is built *first* and is the most important
artifact in the repo. Every subsequent change is judged against it. If a change can't be measured,
it isn't done.

---

## 3. The plan (seven phases)

### Phase 1 — Eval harness first (before the router exists)

**Objective:** a golden question set that defines "correct" for the whole system.

- [ ] Write 50–100 questions with known-correct answers, organized into slices:
  - **SQL slice** — factual/aggregate (e.g. "smallest winning margin ever?", "most GC top-10s since 2000 by team").
  - **Narrative slice** — story questions (e.g. "tell me the story of the 1989 race").
  - **Ambiguous slice** — under-specified questions that should trigger clarification.
  - **Adversarial slice** — questions the data *cannot* answer, to test refusal vs hallucination.
- [ ] Hand-verify each expected answer directly against the CSVs.
- [ ] Build a runner that scores accuracy per slice and prints a summary table.
- [ ] Commit the golden set as a versioned file (`evals/golden.jsonl`).

**Done when:** `make eval` runs end-to-end and reports a per-slice score (even against a stub agent).

### Phase 2 — Explicit router as a system, not an ad-hoc loop

**Objective:** the SQL-vs-narrative decision is an explicit, independently testable step.

- [ ] Implement the router as a discrete step with a typed output (`route: sql | rag | clarify`).
- [ ] Add a **routing-accuracy** metric to the eval harness, separate from answer quality.
- [ ] Decide orchestration deliberately: plain function-calling for the MVP; document *why*
      (10k rows doesn't need LangGraph / Agent SDK — but state the tradeoff explicitly).
- [ ] Define the tool interfaces (`query_sql`, `narrate`) as clean contracts.

**Done when:** routing accuracy is reported as its own number and I can justify the orchestration choice in one paragraph.

### Phase 3 — RAG half, built for messy data

**Objective:** grounded narrative answers that survive imperfect source data.

- [ ] Generate the narrative corpus **deterministically** from rows (each sentence traceable to a
      specific row/edition — no hallucinated prose).
- [ ] Chunk by meaningful unit (edition, rider-career, stage) and record row provenance per chunk.
- [ ] Implement **hybrid retrieval**: semantic (embeddings) + keyword (BM25).
- [ ] Add a **reranking** pass over the combined candidates.
- [ ] Handle out-of-scope gracefully ("I don't have that") instead of inventing.

**Done when:** narrative-slice answers cite the rows they rest on, and retrieval recall is measured on a small labelled set.

### Phase 4 — SQL half, guarded

**Objective:** trustworthy aggregate answers with hallucination control.

- [ ] Load CSVs into a single DuckDB file; add a light validation/cleaning layer for known scrape errors.
- [ ] Generate **read-only**, schema-constrained SQL; parameterize; enforce statement timeouts.
- [ ] Reject anything that isn't a `SELECT`; never expose write paths.
- [ ] Eval checks the **result is correct**, not merely that the SQL is valid.

**Done when:** SQL-slice accuracy is reported and no generated query can mutate or hang the DB.

### Phase 5 — Groundedness check + observability

**Objective:** treat evaluation and observability as first-class, because the system is non-deterministic.

- [ ] Add a faithfulness check: every figure in the final answer must appear in the retrieved rows/results; flag violations.
- [ ] Trace each request: route taken, tool calls, tokens, latency, cost (LangSmith / Langfuse or equivalent).
- [ ] Apply prompt caching where it helps; record a **cost-per-query** figure.
- [ ] Add p50/p95 latency to the metrics table.

**Done when:** a groundedness rate, cost/query, and p95 latency all appear in the eval output.

### Phase 6 — Ship it as a service (not a notebook)

**Objective:** demonstrate end-to-end deployment, the prototype-vs-professional line.

- [ ] Wrap the pipeline in a FastAPI service (request validation, error handling, async).
- [ ] Containerize with Docker; deploy to a managed service with a reachable URL.
- [ ] Add secrets handling, API-key management, and basic rate limiting.
- [ ] Ship a minimal chat UI over the endpoint.

**Done when:** a stranger can open the URL and ask a question; nothing runs only in a notebook.

### Phase 7 — Expose as an MCP server

**Objective:** make the same tools usable by any agent client — a current differentiator.

- [ ] Expose `query_gc`, `compare_editions`, `rider_career`, `narrate` as MCP tools.
- [ ] Write clear tool descriptions (they double as hallucination control on the model side).
- [ ] Verify the server works from an MCP client end-to-end.
- [ ] Document install/connect steps in the README.

**Done when:** the project is usable both as the hosted app and as an MCP server, with docs for each.

---

## 4. Success metrics (report these in the README)

| Metric | What it shows |
|---|---|
| Answer accuracy (overall + per slice) | Core quality; the headline number. |
| Routing accuracy | The router works as an isolated component. |
| Groundedness / faithfulness rate | Hallucination control. |
| Retrieval recall (RAG slice) | The retrieval stack actually finds the right rows. |
| Refusal rate on adversarial slice | System declines instead of inventing. |
| p50 / p95 latency | Production-awareness. |
| Cost per query | Cost optimization — the underrated senior signal. |

---

## 5. Tech choices (opinionated, with justification)

| Layer | Choice | Why (and the alternative) |
|---|---|---|
| Store / SQL | **DuckDB** | ~10k rows fit in one file; zero infra. (Not Postgres/Snowflake — overkill.) |
| Orchestration | **Plain function-calling** for MVP | Small, legible; upgrade to LangGraph/Agent SDK only if state demands it. |
| Retrieval | **Hybrid (embeddings + BM25) + reranker** | The 2026 default; keyword catches exact names/years, semantic catches intent. |
| Observability | **Langfuse / LangSmith** | Traces, tokens, latency, cost in one place. |
| Serving | **FastAPI + Docker** | Standard, async, containerized, deployable anywhere. |
| Interop | **MCP server** | Differentiator; lets any agent reuse the tools. |

---

## 6. Milestones (always keep something demoable)

1. **M1 — Eval skeleton + SQL MVP.** Golden set + DuckDB + guarded SQL tool answering the SQL slice.
2. **M2 — Router + RAG.** Explicit router, deterministic corpus, hybrid retrieval, narrative slice.
3. **M3 — Groundedness + observability.** Faithfulness check, tracing, cost/latency numbers.
4. **M4 — Ship.** FastAPI + Docker + deployed URL + minimal UI.
5. **M5 — MCP + writeup.** MCP server, README case study, final metrics table.

Each milestone is independently demoable and independently defensible in an interview.

---

## 7. Suggested repo structure

```
tour-historian/
├── data/                # source CSVs + build step to DuckDB
├── src/
│   ├── router.py        # explicit route decision
│   ├── tools/
│   │   ├── sql.py       # guarded, read-only text-to-SQL
│   │   └── rag.py       # hybrid retrieve + rerank
│   ├── corpus.py        # deterministic narrative generation from rows
│   ├── guardrails.py    # groundedness / faithfulness check
│   └── app.py           # FastAPI service
├── mcp/                 # MCP server exposing the tools
├── evals/
│   ├── golden.jsonl     # versioned golden question set
│   └── run.py           # scorer (accuracy, routing, groundedness, cost, latency)
├── ui/                  # minimal chat frontend
├── Dockerfile
├── Makefile             # make eval / make serve / make mcp
└── README.md            # the deep writeup (architecture · tradeoffs · metrics · failure modes)
```

---

## 8. The writeup (what makes this a portfolio piece)

The README is the interview answer. It must cover:

- **Architecture** — the router and two tools, and why hybrid.
- **Tradeoffs** — deterministic corpus vs. real docs; plain function-calling vs. a graph; DuckDB vs. a warehouse.
- **Metrics** — the full table from §4, with real numbers.
- **Failure modes** — what broke (bad routes, scrape errors, ambiguous queries) and how I handled each.
- **What's next** — the honest "if I had another week" section.

> One strong system explained in depth beats five shallow ones. This project *is* that walkthrough.
