# Tour Historian — Engineering Plan Review (reconciled)

> Produced by `/plan-eng-review` (gstack) on 2026-07-15, with a Codex (gpt-5.5) outside voice.
> Reviewed against the reconciled scope (BRAINSTORM wins where it conflicts with the older Plan.md).

## Context

`Plan-TdF-project` is pivoting to **Tour Historian**: a local, single-user natural-language
Q&A tool over 122 years of Tour de France CSV data (~13,100 rows across 4 CSVs). The old
`tdf_analyst` stage-report system is dead (git-deleted, confirmed by the user). Two planning
docs exist and **disagree**: `Plan.md` still carries the original 7-phase portfolio framing
(Docker, cloud deploy, MCP, cost/latency tables), while
`.claude/sdd/features/BRAINSTORM_TOUR_HISTORIAN.md` already cut that down to a local tool with
hybrid RAG kept.

This review walked Architecture → Code Quality → Tests → Performance, then an independent Codex
outside voice. Nine decisions were made interactively; they are the spine of this plan. The
outcome: the architecture is sound, but the *narrative half needs a hard authority boundary* and
several correctness-critical pieces (cleaning inventory, stable row IDs, constrained SQL, entity
resolution) were under-specified and are now first-class tasks.

## Reconciled scope (what we're building)

Router (`sql | rag | clarify | refuse`) over two tools:
- **SQL tool** — guarded, read-only DuckDB text-to-SQL. **Sole authority for any fact/number/ranking.**
- **RAG tool** — deterministic corpus generated from rows, indexed in **Chroma** (embeddings) +
  BM25, with a **local cross-encoder reranker**. Scoped to **narrative recap + fuzzy discovery only** — never factual authority.

Plus: a deterministic **facts module** both paths consume, a groundedness check, a golden eval
set, and a local **FastAPI + minimal chat UI**. **Not** in scope: Docker, cloud deploy, rate
limiting, MCP server, cost/latency metrics tables.

## Decisions locked in this review

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | Review against reconciled scope (brainstorm wins) | `Plan.md` is stale; reconcile before build |
| D2 | Build the full pipeline in one pass | User choice; internal ordering constraint applies (see failure modes) |
| A1 | **Separate Chroma vector store**; DuckDB for SQL only | User choice; keep DuckDB as the SQL engine (best fit for this analytical, static, single-file workload — SQLite the only real alternative, DuckDB wins on aggregate SQL ergonomics) |
| A2 | **Single-shot router**, no fallback | User choice; groundedness check + evals carry misroute detection. UI must expose the route taken (see T14) |
| C1 | **Single deterministic facts module** consumed by SQL path + corpus | DRY; closes the Chroma↔SQL drift risk from A1 |
| T1 | **Dedicated hand-verified unit fixtures** for cleaning layer + facts module | Trust anchor; isolates failures to one unit test, not a vague eval miss |
| P1 | **Local cross-encoder reranker** (no hosted API) | Zero per-query cost, stays fully local |
| OV1 | **SQL = sole factual authority; RAG = recap + discovery**; answerability taxonomy refuses causal/"why" questions | CSVs contain no causality; kills the "confident wrong story" failure |
| OV2 | Cross-era superlatives **scoped/caveated by default, unnormalizable ones refused**; encode known discontinuities | 122 years of changing formats make raw superlatives misleading |

## What already exists

- `data/raw/*.csv` (4 files, ~13,100 rows) + `data/fetch_data.py`. That's it — clean slate.
- Real schema is richer than `Plan.md` states: riders carry `Rider No., ResultType, Number of
  stages`; stages carry `TotalTDFDistance, Leader`. Reconcile in the schema step.
- Old `tdf_analyst` (git history only): dead, but a reference for verifier/retrieval/tracing
  patterns if ever wanted. Not reused.

## Architecture (target data flow)

```
                         ┌──────────────┐
   user question ───────►│    ROUTER    │  sql | rag | clarify | refuse  (single-shot, A2)
                         └──────┬───────┘   route is surfaced in the UI
             factual/agg/number │  narrative recap / fuzzy discovery
                    ┌───────────┴───────────┐
                    ▼                       ▼
          ┌───────────────────┐   ┌───────────────────────┐
          │  SQL TOOL         │   │  RAG TOOL             │
          │  DuckDB, read-only│   │  Chroma (embeddings)  │
          │  constrained,     │   │  + BM25 + local       │
          │  SELECT-only,     │   │  cross-encoder rerank │
          │  no file/ext acc. │   │  recap + discovery    │
          └────────┬──────────┘   └───────────┬───────────┘
                   │                           │
                   │        ┌──────────────────┘
                   ▼        ▼
          ┌────────────────────────────┐      ┌───────────────────────────┐
          │  FACTS MODULE (C1)         │◄─────┤  DETERMINISTIC CORPUS      │
          │  pure fns over DuckDB;     │      │  generated FROM facts      │
          │  canonical standings/gaps/ │      │  module (never re-derived) │
          │  jersey holders + row IDs  │      └───────────────────────────┘
          └────────┬───────────────────┘
                   ▼
          ┌────────────────────────────────────────────┐
          │  GROUNDEDNESS CHECK                         │  every figure traces to a SQL/facts row;
          │  + answerability taxonomy (OV1)             │  causal/"why" & unnormalizable cross-era
          │  + graceful refusal (OV1/OV2)               │  (OV2) → refuse, don't narrate
          └────────┬───────────────────────────────────┘
                   ▼
          grounded answer  ·  visible citations · route/tool used · "why I can/can't answer" (T14)
```

## Recommended approach — implementation tasks

Synthesized from the review's findings. P1 blocks a trustworthy MVP; P2 lands same effort.

- [ ] **T1 (P1)** — docs — Reconcile `Plan.md` to the reconciled scope + the 9 decisions above; delete the stale Docker/MCP/cost-table sections. *Surfaced by: Codex #1 (internal inconsistency).*
- [ ] **T2 (P1)** — data — DuckDB build step; assign **stable deterministic row IDs before any cleaning/corpus/indexing** so citations survive a refetch. Reconcile the richer real schema. *Files: `data/`, `src/…/data.py`. Codex #11.*
- [ ] **T3 (P1)** — data — **Cleaning inventory**: enumerate known scrape errors, classify each patch / exclude / surface-uncertainty; one regression fixture per error (raw row → corrected). *Codex #10, T1 fixtures.*
- [ ] **T4 (P1)** — facts — Deterministic **facts module** (pure fns over DuckDB) for standings/gaps/jersey holders; hand-verified fixtures for a handful of editions. Both SQL formatting and corpus consume it. *C1, T1.*
- [ ] **T5 (P1)** — sql — **Constrained** read-only SQL: lock the DuckDB connection down (no file access, no extension loading, `SELECT`-only, parameterized, statement timeout) — "reject non-SELECT" alone is insufficient. Unit tests assert each guard *fires*. *Codex #9, Test review.*
- [ ] **T6 (P1)** — router — Router with typed output + routing-accuracy eval; include an **adversarial "factual question routed to RAG"** eval case (A2 risk). *A2, Test review.*
- [ ] **T7 (P1)** — guardrails — **Answerability taxonomy**: supported question types; causal/"why"/tactics questions **refuse** (data has no causality); explicit **men-vs-women default policy** for ambiguous "Tour de France". *OV1, Codex #4/#7.*
- [ ] **T8 (P1)** — entity — **Single shared entity-resolution module**: aliases + nicknames + accents/casing + team/sponsor history; fuzzy match with a confidence threshold that refuses rather than silently mismaps. Used by both SQL binding and retrieval. *C2, Codex #8.*
- [ ] **T9 (P1)** — corpus — Deterministic corpus generator consuming the facts module (T4); chunk by edition/rider-career/stage; record row-ID provenance per chunk. *Plan phase 3.*
- [ ] **T10 (P1)** — rag — Hybrid retrieval: Chroma embeddings + BM25 + local cross-encoder rerank. Define a **retrieval-recall labeling policy** (what is the "correct chunk" for "editions like 1989") before the metric is measured. *P1, Codex #13.*
- [ ] **T11 (P1)** — guardrails — Groundedness check: every figure in a final answer must trace to a SQL/facts row; because RAG is not factual authority (OV1), any number in a narrative answer references the facts module. *OV1, Codex #4.*
- [ ] **T12 (P2)** — sql/guardrails — Cross-era handling: encode known discontinuities (WWI/WWII gaps, women's editions from 2022) as data; scope/caveat superlatives by default, refuse the unnormalizable. *OV2.*
- [ ] **T13 (P1)** — evals — Golden set (50–100 Qs) across SQL / narrative / ambiguous / adversarial slices, hand-verified against CSVs. *Plan phase 1.*
- [ ] **T14 (P2)** — ui — FastAPI + minimal chat UI that shows **visible citations, the route/tool used, and "why I can/can't answer this"** states — trust is the product, so it must be visible. *Codex #16, A2.*
- [ ] **T15 (P2)** — evals — **Anti-circularity guard**: external manual spot-checks for headline facts, independent of the facts module, so evals prove correctness not just internal consistency. *Codex #12.*

## Failure modes (new codepaths)

| Codepath | Realistic failure | Test? | Error handling? | Silent? |
|---|---|---|---|---|
| Router (single-shot) | factual Q → RAG → fluent wrong number | T6 adversarial eval | groundedness check (T11) | **would be silent without T11/T14** → critical, mitigated |
| Constrained SQL | generated SQL uses a DuckDB-absent function | T5 + one self-correction retry | executor error → retry | no (visible retry) |
| Facts/cleaning | a scrape error slips through | T3 per-error fixture | fixture fails in CI | no |
| Corpus↔Chroma | corpus text states a number SQL disagrees with | closed by C1 (shared facts) | n/a by construction | no |
| Cross-era superlative | "most dominant ever" answered on raw numbers | T12 + eval case | scope/caveat/refuse | **would be silent without T12** → mitigated |
| Index provenance | citations break after CSV refetch | T2 stable row IDs | n/a | no |

**Build-ordering constraint (D2, one pass):** even building everything in one milestone, the
internal order is fixed — **row IDs (T2) → cleaning (T3) → facts (T4) → corpus (T9) → Chroma
index (T10)** — or the vector index gets rebuilt repeatedly. This is Codex's sharpened version
of the sequencing concern; it does not reopen D2.

## Parallelization (git worktrees)

| Lane | Tasks | Shared modules | Depends on |
|------|-------|----------------|------------|
| A (data spine) | T2 → T3 → T4 | `data/`, facts | — |
| B (SQL) | T5 → T6 → T12 | `tools/sql.py`, router | facts (T4) |
| C (RAG) | T9 → T10 | `corpus.py`, `tools/rag.py`, Chroma | facts (T4) |
| D (guardrails/entity) | T7, T8, T11 | `guardrails.py`, entity | facts (T4) |
| E (evals/ui) | T13, T14, T15 | `evals/`, `ui/` | most of the above |

Execution: **Lane A first** (everything depends on the facts module). Then **B, C, D in
parallel worktrees** (they share only the read-only facts module). Merge, then **E**. Flag:
B and D both touch the router/guardrail boundary — coordinate the router contract before splitting.

## NOT in scope (explicitly deferred)

- Docker / cloud deploy / public URL / rate limiting — local single-user tool.
- MCP server — deferred, revisit after core works.
- Cost-per-query + p50/p95 metrics tables — portfolio signal, not tool utility.
- LangGraph / Agent SDK — plain function-calling suffices for a 2-tool router.
- External narrative sources (race reports, causality) — would change the project; if narrative
  depth is wanted later, that's a separate scope, not a shortcut here.

## Verification

- `make eval` runs end-to-end and prints per-slice accuracy (SQL / narrative / ambiguous /
  adversarial) + routing accuracy + groundedness rate + retrieval recall.
- `pytest` green, including: per-scrape-error cleaning fixtures (T3), facts-module edition
  fixtures (T4), SQL guard-fires tests (T5), the factual→RAG adversarial route (T6), a
  groundedness test that injects a wrong number and asserts it's flagged (T11).
- Manual: from the local UI, ask a factual Q ("smallest winning margin ever?") and confirm the
  answer shows the route, cites rows, and carries an era caveat; ask a causal Q ("why did X
  lose in 1989?") and confirm a refusal, not an invented story.

## Outside voice — Codex (gpt-5.5) findings not already folded above

Additive gaps captured as tasks: internal doc inconsistency (T1), narrative underspecified /
answerability taxonomy (T7), groundedness too weak (T11), cross-era danger (T12), men/women
policy (T7), entity resolution beyond aliases (T8), DuckDB guardrails insufficient (T5), cleaning
hand-waved (T3), stable row IDs (T2), eval circularity (T15), recall labeling undefined (T10),
UI must show trust state (T14). Strategic note (not adopted, recorded): Codex argued the tool may
be overbuilt and a semantic SQL/facts engine alone could suffice — user deliberately keeps RAG
(Path B), now correctly constrained to non-factual roles (OV1).

## Unresolved decisions
- A2 residual: single-shot router has no live fallback; mitigation is UI route-visibility (T14) +
  user-initiated retry of the other path, not an automatic second attempt. Revisit if live
  misroutes prove common.
