# DEFINE: Tour Historian

> A local, single-user natural-language Q&A tool over 122 years of Tour de France data where every fact traces to a source row and unanswerable questions are refused, not invented.

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | TOUR_HISTORIAN |
| **Date** | 2026-07-15 |
| **Author** | define-agent |
| **Status** | ✅ Shipped (2026-07-16) |
| **Clarity Score** | 15/15 |

---

## Problem Statement

There is no fast, trustworthy way to ask free-form questions across the full Tour de France
history (men 1903–2025, women 2022–2025) without hand-querying four CSVs. A generic LLM will
hallucinate names, numbers, and "stories" the data cannot support. The need is a tool that
answers factual and narrative questions **correctly**, cites the exact rows behind every figure,
and **refuses** when the data can't answer — instead of inventing.

---

## Target Users

| User | Role | Pain Point |
|------|------|------------|
| The builder/operator (you) | Sole user, runs it locally | Wants trustworthy free-form answers across 122 years of TdF data without writing SQL by hand; can't trust a plain LLM not to fabricate figures or causal "stories." |

Single-user, local tool. No multi-tenant, auth, or external-user personas.

---

## Goals

| Priority | Goal |
|----------|------|
| **MUST** | Factual/aggregate questions answered by guarded read-only DuckDB SQL, which is the **sole authority for any fact, number, or ranking**. |
| **MUST** | Every figure in a final answer traces to a source row (groundedness), or the answer is refused. |
| **MUST** | An explicit router (`sql \| rag \| clarify \| refuse`) with its own measured accuracy. |
| **MUST** | A golden eval set (SQL / narrative / ambiguous / adversarial slices) that gates correctness, hand-verified against the CSVs. |
| **MUST** | A single deterministic **facts module** consumed by both the SQL path and the corpus generator (no divergent fact computation). |
| **MUST** | Answerability taxonomy: causal/"why"/tactics questions are refused (the data has no causality). |
| **SHOULD** | Hybrid RAG (deterministic corpus in Chroma + BM25 + local cross-encoder rerank) for **narrative recap + fuzzy discovery only** — never factual authority. |
| **SHOULD** | A local FastAPI + minimal chat UI that surfaces citations, the route/tool used, and "why I can/can't answer this." |
| **SHOULD** | Shared entity-resolution module (aliases, nicknames, accents/casing, team/sponsor history) with a confidence threshold that refuses rather than mismaps. |
| **COULD** | Cross-era normalization: encode known discontinuities (WWI/WWII gaps, women's editions from 2022); scope/caveat superlatives, refuse the unnormalizable. |

---

## Success Criteria

Measurable eval thresholds (the "strict" quality bar — facts near-absolute, grounding a hard gate):

- [ ] **SQL-slice answer accuracy ≥ 95%** (result values correct, not merely valid SQL).
- [ ] **Groundedness = 100%** — ANY ungrounded number in a final answer is a hard failure.
- [ ] **Routing accuracy ≥ 90%**, reported as its own number separate from answer quality.
- [ ] **Retrieval recall@10 ≥ 0.80** on the labelled narrative set.
- [ ] **Adversarial-slice refusal ≥ 95%** — the system declines unanswerable questions instead of inventing.
- [ ] `make eval` runs end-to-end and prints all of the above per-slice.
- [ ] A stranger-simple manual check passes: a factual Q shows route + row citations + era caveat; a causal Q ("why did X lose in 1989?") returns a refusal, not a story.

---

## Acceptance Tests

| ID | Scenario | Given | When | Then |
|----|----------|-------|------|------|
| AT-001 | Factual happy path | DuckDB built from cleaned CSVs | User asks "smallest winning margin ever?" | Router → SQL; answer is the correct value, cites the row(s), and carries an era/format caveat |
| AT-002 | Narrative recap | Corpus indexed in Chroma | User asks "what happened in the 1989 race?" | Router → RAG; a structured statistical recap grounded in rows; any number references the facts module |
| AT-003 | Causal refusal | Answerability taxonomy active | User asks "why did Fignon lose in 1989?" | System refuses (data has no causality) rather than narrating a cause |
| AT-004 | Adversarial / out-of-scope | Golden adversarial slice | User asks something the CSVs cannot answer | System refuses ("I don't have that"), counts toward refusal ≥95% |
| AT-005 | Misroute containment | Single-shot router | A factual question is routed to RAG | Groundedness check flags the ungrounded number; answer is not emitted as fact; route is visible in UI |
| AT-006 | SQL guard | Constrained DuckDB connection | Generated SQL is non-SELECT or touches files/extensions | Query is rejected; a unit test asserts the guard fires |
| AT-007 | Cross-era superlative | Known discontinuities encoded | User asks "most dominant rider ever?" | Answer is scoped/caveated, or refused if unnormalizable — never a clean-but-false number |
| AT-008 | Entity resolution | Shared alias/fuzzy module | User asks about "the Badger" / "Pogačar" | Resolves to the canonical rider; below confidence threshold it asks/refuses rather than mismapping |
| AT-009 | Provenance survives refetch | Stable row IDs assigned pre-index | CSVs are refetched and rebuilt | Existing citations still resolve to the same rows |

---

## Out of Scope

- Docker / cloud deployment / public URL / rate limiting (local single-user tool).
- MCP server (deferred, revisit after core works — not cut).
- Cost-per-query and p50/p95 latency as headline/gating metrics.
- LangGraph / Agent SDK orchestration (plain function-calling suffices for a 2-tool router).
- External narrative sources (race reports, tactics, causality) — would change the project; a separate scope, not a shortcut.
- Any reuse/adaptation of the dead `tdf_analyst` code; rebuilding the original data-viz dashboard.

---

## Constraints

| Type | Constraint | Impact |
|------|------------|--------|
| Technical | Data is static, small (~13,100 rows), structured, scraped with known errors | Requires a cleaning/validation layer; enables DuckDB single-file, no warehouse |
| Technical | RAG must never be the authority for facts/numbers/rankings | Groundedness routes all figures through SQL/facts module |
| Technical | Local-only; no cloud, Docker, auth, or rate limiting | FastAPI runs locally; no infra/secrets management |
| Technical | Separate stores: DuckDB (SQL) + Chroma (vectors) | A sync/provenance boundary exists; mitigated by the single facts module + stable row IDs |
| Resource | Single developer, personal project | Favor plain function-calling, boring tech, minimal moving parts |

---

## Technical Context

| Aspect | Value | Notes |
|--------|-------|-------|
| **Deployment Location** | `src/` (fresh package), `data/`, `evals/`, `ui/` | Clean-slate build; do not adapt `tdf_analyst` |
| **KB Domains** | text-to-SQL, hybrid retrieval (embeddings + BM25 + rerank), RAG grounding, FastAPI | Patterns to consult in DESIGN |
| **IaC Impact** | None | Local-only tool by decision |

---

## Data Contract

### Source Inventory
| Source | Type | Volume | Freshness | Owner |
|--------|------|--------|-----------|-------|
| `men_riders.csv` | Static CSV | ~10,180 rows | Static / manual refetch (`data/fetch_data.py`) | LeTourDataSet |
| `men_stages.csv` | Static CSV | ~2,414 rows | Static / manual refetch | LeTourDataSet |
| `women_riders.csv` | Static CSV | ~467 rows | Static / manual refetch | LeTourDataSet |
| `women_stages.csv` | Static CSV | ~34 rows | Static / manual refetch | LeTourDataSet |

### Schema Contract (real headers — richer than the original plan stated)
| Column | Type | Constraints | PII? |
|--------|------|-------------|------|
| riders: `Rank, Rider, Rider No., Team, Times, Gap, Year, Distance (km), Number of stages, ResultType, TotalSeconds, GapSeconds` | mixed INT/VARCHAR | `Year`+`Rider` identify a row; assign a stable synthetic row ID | Rider names (public sporting record) |
| stages: `Year, TotalTDFDistance, Stages, Start, End, Winner of stage, Yellow/Green/Polka-dot/White Jersey, Leader` | mixed INT/VARCHAR | `Year`+`Stages` identify a row; stable synthetic row ID | Names (public) |

### Completeness / Integrity Metrics
- Stable deterministic row IDs assigned **before** cleaning/corpus/indexing so citations survive refetch.
- Cleaning inventory: every known scrape error enumerated and classified patch / exclude / surface-uncertainty, with one regression fixture each.
- Zero divergence between SQL-reported facts and corpus-stated facts (guaranteed by the shared facts module).

### Lineage Requirements
- Row-ID provenance recorded per corpus chunk; every final-answer figure traces to a source row.

---

## Assumptions

| ID | Assumption | If Wrong, Impact | Validated? |
|----|------------|------------------|------------|
| A-001 | DuckDB's SQL dialect is expressive enough and LLM SQL-gen error rate is low with schema + examples | Would need heavier query-builder constraints or dialect coaching | [ ] |
| A-002 | Chroma + BM25 + a local cross-encoder rerank hit recall@10 ≥ 0.80 on synthetic corpus prose | Would need better chunking, a stronger reranker, or reduced RAG scope | [ ] |
| A-003 | "Known scrape errors" are finite and enumerable | Cleaning becomes open-ended; may need uncertainty-surfacing over patching | [ ] |
| A-004 | A single-shot router hits ≥90% routing accuracy | Would need router confidence + clarify fallback (currently declined) | [ ] |
| A-005 | Narrative questions are satisfied by statistical recap (no causality) | Users may expect real "stories"; would require external sources (out of scope) | [ ] |

---

## Clarity Score Breakdown

| Element | Score (0-3) | Notes |
|---------|-------------|-------|
| Problem | 3 | Specific: trustworthy local NL Q&A over a known dataset, with refusal over invention |
| Users | 3 | Single builder/operator, clear pain point |
| Goals | 3 | Prioritized MUST/SHOULD/COULD, grounded in the review's locked decisions |
| Success | 3 | Numeric eval thresholds set (strict bar) |
| Scope | 3 | Explicit in/out boundaries carried from the review |
| **Total** | **15/15** | |

---

## Open Questions

None blocking. Two to confirm during DESIGN:
1. Exact chunking unit(s) for the corpus (edition vs rider-career vs stage) that best serve recall@10.
2. Which local cross-encoder model and embedding model to pin.

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-07-15 | define-agent | Initial version, extracted from ENG_REVIEW_TOUR_HISTORIAN.md; strict quality bar set |

---

## Next Step

**Ready for:** `/design .claude/sdd/features/DEFINE_TOUR_HISTORIAN.md`
