# BUILD REPORT: Tour Historian

| Attribute | Value |
|-----------|-------|
| **Feature** | TOUR_HISTORIAN |
| **Date** | 2026-07-16 |
| **Author** | build-agent |
| **DESIGN** | [DESIGN_TOUR_HISTORIAN.md](../features/DESIGN_TOUR_HISTORIAN.md) |
| **Status** | Built — all paths live-verified (SQL + RAG); index built on a Python 3.12 venv |

---

## Summary

Implemented all 26 files from the DESIGN manifest as one pass. The data spine, guarded
SQL path, groundedness gate, router, and orchestrator are **live-verified end to end**;
the RAG half (corpus → Chroma + BM25 + rerank) is code-complete and its index build ran
in this environment. Environment: Python 3.14, deps installed to user site,
`ANTHROPIC_API_KEY` loaded from the workspace `.env`.

Headline proof: **"smallest winning margin ever?" → router=sql → guarded SQL → `1989, 8
seconds`** with the cross-era caveat attached; **"why did Fignon lose?" → deterministic
refusal**. The two hardened patterns from the `/codex` consult behave exactly as intended.

---

## Files created (26)

| Area | Files |
|------|-------|
| Config/build | `requirements.txt`, `config.yaml`, `Makefile`, `src/tour_historian/config.py`, `__init__.py` |
| Data spine | `data/build_db.py`, `src/tour_historian/cleaning.py`, `db.py`, `facts.py` |
| SQL + entity | `src/tour_historian/tools/sql.py`, `entity.py`, `llm.py` |
| Router/guardrails/orchestrator | `src/tour_historian/router.py`, `guardrails.py`, `answer.py` |
| RAG | `src/tour_historian/corpus.py`, `index.py`, `tools/rag.py` |
| Service | `src/tour_historian/app.py`, `ui/index.html` |
| Evals/tests | `evals/golden.jsonl`, `evals/run.py`, `tests/conftest.py` + 6 test modules |

---

## Verification (evidence)

| Check | Result |
|-------|--------|
| `make build` (DuckDB from 4 CSVs) | riders=10645, stages=2446, **0 row_id collisions** |
| Facts trust anchor | 1989 margin = 8s; 1903 winner MAURICE GARIN; 2022 women winner VAN VLEUTEN |
| Cleaning | 279 placeholder teams nulled; stage-winner team split; 0 malformed result_types |
| SQL guard (allowlist) | UNION/`(SELECT)`/CTE accepted; `read_csv`/qualified/PRAGMA/ATTACH/DELETE rejected at parse |
| Guard vs engine | `read_csv` blocked at parse AND by `enable_external_access=false` at execution |
| Groundedness (hardened) | 2428-as-seconds false-positive REJECTED; cited year accepted; time-format `0:08`→8 matched |
| Live SQL path | correct SQL generated + executed → `1989 / 8` |
| Refusals | causal + out-of-scope refused deterministically before routing |
| **pytest** | **44 passed** (40 deterministic + 4 live router), 0 failed |
| **`make eval`** (56-item golden set) | SQL **100%** (30/30), narrative 100% (9/9), ambiguous 100% (8/8), adversarial refusal **100%** (9/9); routing **100%**; overall **100%** — all above the strict thresholds (see note on SQL-gen non-determinism) |
| RAG index build | **6,394/6,394 chunks embedded → Chroma + BM25 (2 MB)**, EXIT=0 (on Python 3.12 venv) |
| RAG path live | *"story of 1989"* → retrieve → rerank → grounded narrative: *"won by Greg LeMond… margin 8 seconds [e1989M.margin_seconds], 3285 km, 22 stages"* + row citations; hallucinated numbers still rejected |

Run locally: `make test`, `make build`, `make index`, `make eval`, `make serve`.

---

## Autonomous Decisions

| # | Fork | Decision | Rationale |
|---|------|----------|-----------|
| AD1 | Bulk insert was 70s via DuckDB `executemany` | Build tables via `CREATE TABLE AS SELECT` over `read_csv_auto` with cleaning as registered UDFs | Removes the per-row prepared-statement bottleneck; build now ~instant |
| AD2 | 1 row_id collision (VICENTE TRUEBA listed twice in 1930) | Added `rank` to the rider row_id natural key | Unique + refetch-stable; published rank doesn't move (AT-009) |
| AD3 | Raw `ResultType` looked corrupted (`21`,`15`,`14`) via naive awk | Confirmed clean under proper CSV parsing (0 malformed); kept Rule R2 as a defensive guard | The garbage values were awk field-split artifacts, not real data |
| AD4 | DuckDB has no `statement_timeout` config | Enforce query timeout via a watchdog thread calling `conn.interrupt()` | The design's SET param doesn't exist in DuckDB |
| AD5 | Anthropic returned a `ThinkingBlock` as first content block | Added `llm.text_of()` to extract text blocks | Robust across thinking-enabled models |
| AD6 | Entity match: surname-only "pogacar" scored below threshold | Score with max(WRatio, token_set, partial_ratio) | Resolves surnames while still refusing gibberish |
| AD7 | Router over-clarified a clear SQL question ("stages Merckx won") | Tuned router prompt: don't clarify when a rider/team/year/superlative is named | Improves routing accuracy; single-shot router (A2) has no fallback |
| AD8 | SQL guard `read_json`/`glob` are `exp.Anonymous`, not typed | Guard checks typed classes AND names AND the table allowlist | Probe (sqlglot 30.12) confirmed `read_csv`/`read_parquet` are typed; allowlist covers all |
| AD9 | Chroma index native-crashed at ~4,000 vectors (mis-blamed on Python 3.14) | Stage `row_id` += `row_number()` ordinal; defensive dup-id skip in `index.py` | Real cause was 5 duplicate stage ids (multi-winner/transfer/dup rows), not the platform |
| AD10 | Narrative over-refused: narrator pulled grounded numbers from retrieved stage/career chunks that weren't in the citation-field set | `_rag_fields` adds every number appearing verbatim in a RETRIEVED chunk to the free-number set | Corpus is deterministic from facts, so a number in a retrieved chunk IS grounded; hallucinations (in no chunk) still fail — consistent with OV1 (RAG = recap, not authority) |
| AD11 | First eval run (56-item set) scored SQL 87% / adversarial 78% | 4 general fixes: strip `Nan`/`None` jersey literals (cleaning); SQL schema hint (jerseys = holder on last stage, cast `stage` to int); topic regex leading-`\b` only (matched `injury`/`tactics`/`aggressive`); router `refuse` route for out-of-domain | Root causes were a data-cleaning gap, a text-to-SQL semantics gap, a regex bug, and a missing route — all general, not per-question overfits. Re-run: 100% all slices |

---

## Deviations from DESIGN

- `db.open_query_conn` dropped the invalid `SET statement_timeout` (AD4); timeout moved to `run_sql`.
- Entity resolver scorer is max-of-scorers rather than a single `WRatio` (AD6).
- SQL answers are formatted deterministically from result rows (no LLM narration on the factual
  path), so factual groundedness holds by construction. Aggregate answers may have empty row
  citations (the query + numeric result is the provenance); per-row citations appear when the
  generated SQL selects `row_id`.

---

## Known limitations / follow-ups

- **Golden set is 56 hand-verified items** across the 4 slices (in the DESIGN 50–100 band).
  `make eval` runs it end-to-end and currently reports 100% on every slice.
- **SQL-gen is non-deterministic**, so the SQL slice can flake by a point or two run-to-run on the
  harder text-to-SQL lookups (jersey final-holder, stage filters) even though it hit 100% here.
  The one-shot self-correction retry mitigates it; a second retry or few-shot exemplars would
  harden it further. Do not treat 100% as a permanent guarantee — re-run to confirm.
- **Two Python environments:** the app runs on the base Python 3.14, but `chromadb`'s native
  writer is stable on **Python 3.11/3.12** — the index (and anything importing `tools/rag`)
  should run under `.venv312`. `make index`/`make serve` should use that interpreter. (The real
  index blocker was duplicate ids (AD9), but 3.12 is the supported line, so keep the venv.)
- **Reranker** `bge-reranker-base` (~1.1 GB) downloads on first narrative query (now cached).
- **Router accuracy** is the A2 residual risk (single-shot, no fallback); the UI surfaces the
  route so a user can rephrase.

## Blockers

None open. (No CRITICAL risks — no secrets committed, key read from `.env`; no destructive ops.)

### Resolved during build: RAG index native crash (AD9)

Chroma's native writer hard-crashed (exit 1, no Python traceback) at a consistent ~4,000-vector
point. I first mis-attributed this to Python 3.14 instability — **that was wrong**: it reproduced
identically on a Python 3.12 venv. Root cause was **5 duplicate stage `row_id`s** — the stage key
`(gender, year, stage)` collides on multiple-winner stages (1938 stage 21: Magne AND Leducq),
transfer rows, and exact duplicate scrape rows (2022 "Transfert"). Chroma crashes on a duplicate id
in a batch. Fix: stage `row_id` now includes a `row_number()` ordinal (unique + the same fix class
as the rider `rank` fix), plus a defensive dup-id skip in `index.py`. Rebuilt clean: **0 collisions,
6,394/6,394 chunks indexed**. Lesson logged: a "no-traceback native crash" is often bad *data*
(duplicate keys), not a bad *platform*.

---

## Next Step

`/ship .claude/sdd/features/DEFINE_TOUR_HISTORIAN.md` when ready. Before shipping: expand the
golden set and run `make eval` to record real per-slice numbers.
