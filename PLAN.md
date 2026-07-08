# Plan: AI Cycling Analyst — source-grounded Tour de France tactical-analysis engine

> Output of an `/office-hours` design session + a `/plan-eng-review` architecture pass
> (both gstack). Design doc:
> `C:\Users\Luis\.gstack\projects\Personal-Projects\Luis-unknown-design-20260708-134811.md`
> This is a **design/plan, not code.** No implementation was done in these sessions.

## Location

All work lives in **`Plan-TdF-project/`** (the existing git repo at
`c:\Users\Luis\Desktop\Personal-Projects\Plan-TdF-project`). First step on exit: copy this
plan to `Plan-TdF-project/PLAN.md`, then scaffold the Python project there.

## Context (why this is being built)

Luis is an AI engineer who wants to **level up at AI engineering**, specifically
**source-grounding** — making an LLM reason over real structured data without inventing
facts. The vehicle is an "AI cycling analyst" on the live 2026 Tour de France. It ingests
race data, builds structured stage context, and generates **post-race tactical analysis**
where every sentence is verified against a source of truth; unsupported sentences are
flagged, not hidden. Learning goal, one weekend, historical stages (known results),
deterministic. Previews were cut to keep the weekend focused on grounding depth.

## Chosen approach: B — retrieval + agent + citations (weekend-core)

Agent on a real framework (Claude Agent SDK or LangGraph): `gather(retrieve) → write →
critic(verify each sentence vs its source, force rewrite/cut) → finalize`. Every sentence
carries a citation to its grounding source. The grounding engine is the star; the analysis
demonstrates it. Central premise: **grounded ≠ insightful** — the engine must reward
grounded tactical *interpretation*, not restated facts.

## Decisions locked in eng review (9)

1. **Retrieval scope:** vector store kept in scope (deliberate — wants the vector-DB reps),
   despite being overkill at 3–5 docs.
2. **Grounding rubric:** hand-labeled gold set built FIRST; critic measured against it
   (eval-of-the-eval). Labels use a 4-level taxonomy: `directly_supported /
   reasonable_inference / speculative / contradicted`.
3. **No separate extractor:** verify at whole-**sentence** granularity; writer prompted for
   **one claim per sentence**. (Citations are honestly "sentence citations," not finer.)
4. **Critic loop guard:** cap rewrites at 2–3; on exhaustion, ship with unsupported
   sentences flagged + a low-confidence banner. Never loop, never silently drop, never fabricate.
5. **Hybrid retrieval:** hard facts (results, GC, route profile) in a **deterministic keyed
   store** with exact citations; **vector store only** for the fuzzy tactics/rider KB.
6. **Held-out split:** gold set split into a tuning subset (iterate freely) and a held-out
   subset scored **once** — the reported grounding number comes only from held-out.
7. **Two-axis score (grounding × insight):** alongside grounding pass-rate, track an insight
   signal (count `reasonable_inference` vs `restated_fact`); high-grounding/low-insight = bland,
   flagged. Operationalizes premise #5; prevents the critic from winning by saying nothing.
8. **Baseline:** run the pipeline critic-off vs critic-on on the held-out set; report the
   delta ("grounding X% → Y% with the critic"). This is the headline proof the critic works.
9. **Observability (Langfuse, thin):** instrument the agent graph with Langfuse cloud (free
   tier) for **tracing only** — one trace per run, spans for gather/write/critic/rewrite/score,
   token + cost. Explicitly NOT its dataset/eval features: the gold-set harness stays the sole
   source of the grounding metric. Langfuse = observe (dev-time debugging); gold set = measure.

## Data flow (target)

```
                 ┌─────────────────────────────────────────────┐
   stage sources │ official results ▸ journalism ▸ general KB   │  (source-authority hierarchy)
                 └───────────────┬─────────────────────────────┘
                                 ▼
        ┌──────────────────────────────────────────┐
        │ FACT STORE (deterministic, keyed)         │  hard facts: winner, gaps, GC, route
        │ KB VECTOR STORE (semantic)                │  tactics/rider context only
        └───────────────┬───────────────┬───────────┘
                        ▼               ▼
   gather(retrieve) ─▶ write ─▶ critic(verify each sentence vs its cited source)
                                   │  supported? ──yes──▶ keep + cite
                                   │  no ──▶ rewrite (≤2-3) ──exhausted──▶ flag + low-conf banner
                                   ▼
                               finalize ─▶ two-axis score (grounding × insight)
                                             + baseline delta (critic off vs on)
```

## Build order (verifier-first — decision 6/B)

**Phase 1 (prove the verifier, one stage):**
1. Hand-build structured stage JSON for ONE past stage (route, start list, results, GC,
   2–3 notable events) + the source-authority hierarchy.
2. Author the gold set: ~20-30 sentence claims across the 4-label taxonomy, including
   hand-written **known-good and deliberately-wrong** analyses. Split tuning/held-out.
3. Build the fact store (keyed) + sentence-verifier. **Gate:** verifier must hit its
   agreement bar on the gold set before any writer code exists.

**Phase 2 (the agent, same stage, then widen):**
4. Vector KB (tactics/rider) + hybrid retrieval.
5. Agent graph `gather → write → critic → finalize` on the chosen framework, with the
   rewrite cap + flag-and-ship escape. Wire Langfuse tracing here (span per node) so you
   can debug the critic loop and citations visually from the first run.
6. Two-axis scoring + critic-off/on baseline harness.
7. One stage fully wired end-to-end first; add 2–4 more stages only if time remains.
8. CLI/Markdown grounding report. HTML + Vercel = optional stretch.

## Implementation Tasks
Synthesized from review findings. P1 blocks a complete slice; P2 same-weekend; P3 stretch.

- [ ] **T1 (P1, human ~½ day / CC ~30-45min)** — gold-set — hand-label ~20-30 sentence claims (4-label taxonomy), split tuning/held-out. Verify: labels load, split is disjoint.
- [ ] **T2 (P1, human ~½ day / CC ~45min)** — verifier — source packet + sentence-verifier; validate agreement vs gold set BEFORE the writer. Verify: verifier agreement ≥ bar on held-out.
- [ ] **T3 (P1, human ~½ day / CC ~40min)** — retrieval — hybrid: deterministic keyed fact store (exact cites) + vector store for KB only. Verify: hard-fact citation always resolves to exact source.
- [ ] **T4 (P1, human ~1 day / CC ~1h)** — agent — gather→write→critic→finalize; rewrite cap 2-3, flag-and-ship on exhaustion. Verify: a KB-starved stage ships flagged, not looping/empty.
- [ ] **T5 (P1, human ~2-3h / CC ~30min)** — scoring — two-axis grounding × insight; flag high-grounding/low-insight. Verify: a bland recap scores low insight.
- [ ] **T6 (P1, human ~1-2h / CC ~15min)** — baseline — critic-off vs critic-on on held-out; report delta. Verify: delta computed on same inputs.
- [ ] **T7 (P2, human ~1h / CC ~15min)** — writer — one-claim-per-sentence prompt; cache model outputs as fixtures for determinism. Verify: reruns hit cache, stable output.
- [ ] **T8 (P2, human ~2h / CC ~20min)** — data — source-authority hierarchy in the store. Verify: higher-authority source wins on conflict.
- [ ] **T9 (P3, human ~1-2h / CC ~20min)** — render — CLI/Markdown report; HTML+Vercel optional. Verify: one command regenerates the report.
- [ ] **T10 (P2, human ~30-45min / CC ~15min)** — observability — Langfuse cloud tracing on the agent graph (spans: gather/write/critic/rewrite/score, token+cost); tracing only, not evals. Verify: a full run shows a span tree + a flagged sentence traceable to its critic verdict.

## What already exists (reuse, don't rebuild)

- **Agent framework** (Claude Agent SDK / LangGraph) — use for the graph; do not hand-roll a state machine. **[Layer 1]**
- **Vector store + embeddings** — use an existing library; do not build a retriever.
- **Jinja2 / static render** — only if HTML is pursued (stretch).
- **Langfuse** (observability) — use the hosted SDK / framework callback for tracing; do not build a tracer. Reuse its tracing only, not its eval harness.
- Nothing in-repo yet (`Plan-TdF-project/` is git-init'd, empty).

## NOT in scope (explicitly deferred)

- **Stage previews / forward predictions** — cut in design; removes leakage + forecasting complexity.
- **Prediction-accuracy eval** — different, harder problem; not the learning goal.
- **Live-2026-stage ingestion, daily cron** — stretch after the historical engine works.
- **Tracing (LangSmith/OTel), CI-gated evals** — stretch.
- **Approach C color-tagged two-axis front page** — the insight metric ships as numbers; the visual is stretch.
- **Statistical significance claims** — gold set is small; report numbers honestly as indicative, not significant.

## Failure modes (each new codepath)

| Codepath | Realistic failure | Test? | Error handling? | User sees? |
|---|---|---|---|---|
| Sentence-verifier | true claim flagged unsupported because KB retrieval missed the source (recall vs verification conflation) | gold set incl. retrieval-miss cases | separate retrieval-recall from verify | flagged sentence + reason |
| Critic loop | KB-starved stage → infinite rewrite / empty output | KB-starved fixture | cap 2-3 + flag-and-ship | low-confidence banner |
| Hard-fact citation | vector retriever cites a similar-but-wrong stage's chunk | keyed-store exact-match test | deterministic keyed lookup (facts never semantic) | exact cite or fail |
| Two-axis score | model games grounding by saying nothing | bland-recap fixture | insight signal flags it | low insight score |
| Model calls | API nondeterminism breaks "deterministic" | cached-fixture rerun | cache outputs as fixtures | stable reruns |

No critical gaps (every failure has a planned test + handling + visible signal).

## Parallelization

Mostly sequential (verifier-first gates the agent). One parallel opportunity after Phase 1:
- **Lane A:** T4 agent graph (`src/agent/`)
- **Lane B:** T8 source-authority + additional stage data (`src/retrieval/facts.py`, data)
Lanes A and B are independent once the fact store + verifier exist. T5/T6 wait on T4.

## Verification (how to prove the engine works)

- Verifier agreement ≥ bar on the **held-out** gold set (uncontaminated).
- Every hard-fact citation resolves to an exact source; no semantic match on facts.
- Critic catches and fixes/cuts a seeded unsupported sentence (before/after visible).
- KB-starved stage → flagged output, never a hang or a fabricated claim.
- Baseline delta (critic-off → critic-on) is positive and reported above the fold.
- Two-axis score flags a deliberately bland recap as high-grounding/low-insight.
- One command regenerates the report end-to-end.

## The Assignment (before any agent code)

Hand-build one past stage's structured JSON, then author 3 tactical claims you'd want the
analyst to make and mark which fact grounds each — plus write one deliberately-wrong analysis.
If you can't ground your own 3 claims and can't make the verifier catch the wrong one, the
grounding story doesn't exist yet. This de-risks the whole build in an hour.

## Constraints / housekeeping

- Keys in repo `.env` (`ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`) are **exposed in plaintext —
  rotate them and keep `.env` untracked.** Langfuse adds `LANGFUSE_PUBLIC_KEY` /
  `LANGFUSE_SECRET_KEY` (cloud free tier) — same untracked-`.env` rule.
- `jq` not installed on this machine → `/autoplan` task aggregation unavailable until installed.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Codex Review | `/codex review` | Independent 2nd opinion | 1 | issues_found | 3 substantive folded (insight metric, verifier-first, baseline) + refinements |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | CLEAR | 9 decisions folded (incl. Langfuse tracing, added post-review), 0 critical gaps, 0 unresolved |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **CODEX:** outside voice (gpt-5.5) found 3 substantive gaps the section review missed — no insight metric, no baseline, generation-before-verifier ordering. All three accepted and folded. Minor notes (determinism-via-fixtures, source hierarchy, sentence-citation naming, HTML-optional) folded as plan notes.
- **CROSS-MODEL:** Claude review + Codex agree on the spine (grounding as star, gold set, graceful degradation). No unresolved tension — all 3 Codex additions accepted by the user.
- **VERDICT:** ENG CLEARED — ready to implement. Scope: FULL_REVIEW (vector store kept per user).

NO UNRESOLVED DECISIONS
