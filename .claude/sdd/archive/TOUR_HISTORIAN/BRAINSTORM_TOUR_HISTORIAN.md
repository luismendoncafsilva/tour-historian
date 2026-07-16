# BRAINSTORM: Tour Historian

> Exploratory session to clarify intent and approach before requirements capture

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | TOUR_HISTORIAN |
| **Date** | 2026-07-11 |
| **Author** | brainstorm-agent |
| **Status** | Ready for Define |

---

## Initial Idea

**Raw Input:** Run `/brainstorm` on `Plan-TdF-project/Plan.md` — a highly detailed plan for
"Tour Historian," an AI-native hybrid (SQL + RAG) natural-language interface to 122 years of
Tour de France data.

**Context Gathered:**
- The plan is unusually mature already (7 phases, architecture diagram, tech table, milestones).
- **The working tree is mid-pivot.** The last commit (`b03eb2e`) is a *different, fully built*
  project — `src/tdf_analyst/`: a LangGraph agent graph, a sentence-verifier, a deterministic
  narrative corpus, hybrid retrieval, Langfuse tracing, and a 56-claim gold set with ~90 eval
  fixtures. It generates grounded **stage reports** for a handful of specific stages (tdf2024/2025).
- The working tree has **git-deleted all of that** and rewritten `PLAN.md` into the new
  "Tour Historian" direction — a router + DuckDB text-to-SQL + RAG interface over the *full*
  122-year dataset.
- Raw data confirmed present and matching the plan's schema:
  `men_riders.csv` (10,180 rows), `men_stages.csv` (2,414), `women_riders.csv` (467),
  `women_stages.csv` (34). Fetched via `data/fetch_data.py`.
- Real column headers are slightly richer than the plan states, e.g. riders include
  `Rider No., ResultType, Number of stages`; stages include `TotalTDFDistance, Leader`.

**Technical Context Observed (for Define):**

| Aspect | Observation | Implication |
|--------|-------------|-------------|
| Likely Location | `src/` (fresh package), `data/`, `evals/`, `ui/` | Clean-slate build; do not adapt `tdf_analyst`. |
| Relevant KB Domains | text-to-SQL, hybrid retrieval (embeddings + BM25 + rerank), RAG grounding, FastAPI | Patterns to consult during design. |
| IaC Patterns | None — local-only tool by decision | No Docker/cloud/rate-limiting in scope. |

---

## Discovery Questions & Answers

| # | Question | Answer | Impact |
|---|----------|--------|--------|
| 1 | The last commit is a working stage-report generator — how to treat that existing code? | **Old code is dead/experimental** — ignore it; only raw CSVs + new plan matter. | Clean slate. No salvage/adaptation cost; `tdf_analyst` is reference-only at most. |
| 2 | The narrative corpus is generated from the same rows SQL already has — is vector-RAG genuinely needed? | **Show me the tradeoff** → after review, user chose **Path B (real hybrid RAG)**. | RAG stack stays in scope as a deliberate build, not a formality. |
| 3 | What is the real target for this piece? | **A genuinely useful tool** (correctness + usable interface first; portfolio framing secondary). | Cut portfolio-signal ceremony; keep substance. Re-anchors YAGNI. |
| 4 | How should you interact with the tool? | **Local web chat** (FastAPI + minimal UI), local only. | FastAPI stays; Docker/cloud/deploy/rate-limiting are out. |
| 5 | Keep the MCP server (Phase 7)? | **Defer** — decide after the core works. | MCP out of MVP scope; revisit post-core. |

---

## Sample Data Inventory

> Samples improve LLM accuracy through in-context learning and few-shot prompting.

| Type | Location | Count | Notes |
|------|----------|-------|-------|
| Input files | `data/raw/*.csv` | 4 | Full history. Men riders 10,180 / stages 2,414; women riders 467 / stages 34. Clean, numeric, scraped (known errors). |
| Output examples | `reports/*.md` (deleted, in git history) | 5 | Old stage-report prose — *reference only* for narrate tone, not reused. |
| Ground truth | Hand-verified answers (to be built in Phase 1) | 0 today | Golden eval set is the first artifact to create. |
| Related code | `src/tdf_analyst/*` (deleted, in git history) | ~12 modules | Dead code, but a working reference for verifier / retrieval / tracing patterns if ever needed. |

**How samples will be used:**

- CSV rows are the single source of truth; every SQL result and every narrated sentence must trace to them.
- Old `reports/*.md` can inform the *tone* of the narrate step (grounded, no invented cause/effect).
- The golden set (Phase 1) becomes the few-shot + regression backbone.

---

## Approaches Explored

### Approach B: Router + guarded SQL + real hybrid RAG ⭐ Selected (user choice)

**Description:** Keep the plan's two-tool architecture. Factual/aggregate questions route to a
guarded read-only DuckDB text-to-SQL tool. Narrative/"story" questions route to a RAG tool over a
**deterministically generated** corpus (each sentence traceable to a row/edition), using hybrid
retrieval (embeddings + BM25) plus a reranking pass. A groundedness check gates the final answer.

**Pros:**
- Demonstrates and delivers a full 2026-default retrieval stack (semantic + keyword + rerank).
- Handles fuzzy/semantic queries SQL is awkward at ("editions that felt like 1989", thematic questions).
- Matches the existing plan with minimal rewrite; milestones stay intact.

**Cons:**
- Builds retrieval over prose generated from rows already indexable in SQL — a lossy round-trip.
- More infra, latency, cost, and failure modes; risk that embeddings fuzz an exact query ("1989") SQL nails.
- Grounding is harder than Path A because the model sees retrieved chunks, not just exact rows.

**Why Selected:** User wants the real retrieval stack for its capability and build value, accepting
the extra complexity. Overrides the Path A recommendation deliberately.

---

### Approach A: Router + guarded SQL only; "narrate" is a generation mode (Rejected)

**Description:** Drop the vector store. Both factual and narrative questions pull from SQL;
narrative answers `SELECT` the relevant rows (e.g. all of 1989) and an LLM narrates *only those rows*.
Semantic name resolution handled by a small alias table + fuzzy match, not a vector DB.

**Pros:**
- Grounding trivially perfect (model only sees exact rows); simpler, faster, cheaper, less to break.
- Strictly better *correctness* on the questions this dataset actually gets.

**Cons:**
- No retrieval stack to build or show; weaker on fuzzy/thematic semantic queries.

**Why Rejected:** User explicitly chose to build real hybrid RAG (Approach B) despite this being the
recommendation for a purely "useful tool" goal.

---

### Approach C: Adapt the existing `tdf_analyst` codebase (Rejected)

**Description:** Pivot on top of the deleted stage-report system rather than starting fresh.

**Pros:** Reuses a working verifier, corpus generator, retrieval, and tracing.

**Cons:** Wrong shape (per-stage JSON, not full-history SQL); adaptation likely costs more than a clean build.

**Why Rejected:** User declared the old code dead/experimental. Clean slate chosen.

---

## Data Engineering Context

### Source Systems
| Source | Type | Volume Estimate | Current Freshness |
|--------|------|-----------------|-------------------|
| LeTourDataSet CSVs | Static CSV (4 files) | ~13,100 rows total | Static / manual refetch via `data/fetch_data.py` |

### Data Flow Sketch
```text
[4 CSVs] → [clean/validate] → [DuckDB file] ──► [SQL tool] ──────────────┐
                                   │                                      ├─► [groundedness check] ─► answer + row citations
                                   └► [deterministic corpus] ─► [hybrid retrieve + rerank (RAG tool)] ┘
                          [ROUTER: sql | rag | clarify | refuse] decides which path
```

### Key Data Questions Explored
| # | Question | Answer | Impact |
|---|----------|--------|--------|
| 1 | Expected data volume? | ~13k rows, static. | DuckDB single file; no Spark/warehouse. Confirms plan's non-goal. |
| 2 | Freshness SLA? | None — static dataset, occasional manual refetch. | No pipelines/orchestration needed. |
| 3 | Who consumes the output? | The user (you), via a local web chat. | Local FastAPI + minimal UI; no multi-tenant/auth/rate-limiting. |

---

## Selected Approach

| Attribute | Value |
|-----------|-------|
| **Chosen** | Approach B — Router + guarded SQL + real hybrid RAG |
| **User Confirmation** | 2026-07-11 (explicit: "adopt Path B! Real hybrid RAG") |
| **Reasoning** | Wants the real retrieval stack for capability + build value; accepts added complexity over the simpler SQL-only path. |

---

## Key Decisions Made

| # | Decision | Rationale | Alternative Rejected |
|---|----------|-----------|----------------------|
| 1 | Clean-slate build; ignore `tdf_analyst`. | Old code is a different shape and declared dead. | Adapting the existing stage-report system. |
| 2 | Keep real hybrid RAG (embeddings + BM25 + rerank). | User wants the retrieval stack's capability and build value. | SQL-only narrate mode (Path A). |
| 3 | Re-anchor scope on "genuinely useful tool," not portfolio signal. | Stated goal. Correctness + usability beat exhibit polish. | Keeping the full portfolio-metrics framing. |
| 4 | Interface = local FastAPI + minimal chat UI, local-only. | Usable and demoable without cloud ceremony. | Cloud deploy / Docker / rate limiting. |
| 5 | Defer MCP server. | Decide after the core works. | Building MCP in the MVP. |
| 6 | Add a name/entity alias + fuzzy-match layer. | Real user pain (`Pogačar` ↔ `TADEJ POGAČAR`, nicknames). Cheap, high value. | Relying on the vector store for name resolution. |

---

## Features Removed (YAGNI)

| Feature Suggested | Reason Removed | Can Add Later? |
|-------------------|----------------|----------------|
| Docker + managed cloud deploy + reachable public URL | Local tool for one user; deploy is portfolio ceremony. | Yes |
| API-key management + rate limiting | No external/multi-tenant users. | Yes |
| Cost-per-query + p50/p95 latency metrics table | Portfolio signal, not tool utility. Keep basic timing only if free. | Yes |
| MCP server (Phase 7) | Deferred pending core; unclear personal MCP-client use. | Yes |
| LangGraph / Agent SDK orchestration | ~13k rows + a 2-tool router don't need it; plain function-calling suffices (plan already agrees). | Yes |
| Adapting `tdf_analyst` | Declared dead; wrong shape. | No |

---

## Incremental Validations

| Section | Presented | User Feedback | Adjusted? |
|---------|-----------|---------------|-----------|
| Pivot finding (old code vs new plan) | ✅ | "Old code is dead/experimental." | Yes — clean slate. |
| RAG necessity tradeoff (Path A vs B) | ✅ | Reviewed tradeoff, chose Path B. | Yes — recommendation overridden to B. |
| Goal + interface + MCP scope | ✅ | Useful tool; local web chat; defer MCP. | Yes — cut deploy/MCP ceremony. |

---

## Suggested Requirements for /define

### Problem Statement (Draft)
A single-user, locally-run natural-language interface that answers factual and narrative questions
about 122 years of Tour de France data — correctly, with every figure traceable to a source row,
and with honest refusal when the data can't answer.

### Target Users (Draft)
| User | Pain Point |
|------|------------|
| You (the builder/operator) | No fast, trustworthy way to ask free-form questions across the full TdF history without hand-querying CSVs. |

### Success Criteria (Draft)
- [ ] Golden eval set exists and `make eval` reports per-slice accuracy (SQL / narrative / ambiguous / adversarial).
- [ ] Router classifies `sql | rag | clarify | refuse` with its own reported accuracy number.
- [ ] SQL tool is read-only, `SELECT`-only, timeout-guarded; eval checks *result correctness*, not SQL validity.
- [ ] Narrative answers cite the rows they rest on; retrieval recall measured on a small labelled set.
- [ ] Groundedness check flags any figure not present in retrieved rows/results.
- [ ] Name/entity resolution handles casing + common aliases/nicknames.
- [ ] A local web chat answers a question end-to-end from a browser.

### Constraints Identified
- Data is static, small (~13k rows), structured, and scraped (known errors → cleaning layer required).
- Local-only: no cloud, Docker, auth, or rate limiting in scope.
- Plain function-calling orchestration (no LangGraph) for the MVP.

### Out of Scope (Confirmed)
- Docker / cloud deployment / public URL.
- API-key management and rate limiting.
- Cost-per-query and p50/p95 latency reporting as headline metrics.
- MCP server (deferred, not cut).
- Any reuse/adaptation of the old `tdf_analyst` code.
- Rebuilding the original data-viz dashboard.

---

## Session Summary

| Metric | Value |
|--------|-------|
| Questions Asked | 5 |
| Approaches Explored | 3 (B selected, A + C rejected) |
| Features Removed (YAGNI) | 6 |
| Validations Completed | 3 |
| Duration | ~1 session |

---

## Next Step

**Ready for:** `/define Plan-TdF-project/.claude/sdd/features/BRAINSTORM_TOUR_HISTORIAN.md`
