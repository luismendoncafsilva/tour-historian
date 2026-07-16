# DESIGN: Tour Historian

> Technical design for a local, single-user natural-language Q&A tool over 122 years of Tour de France data, where SQL owns all facts, RAG is scoped to narrative recap, and unanswerable questions are refused.

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | TOUR_HISTORIAN |
| **Date** | 2026-07-15 |
| **Author** | design-agent |
| **DEFINE** | [DEFINE_TOUR_HISTORIAN.md](./DEFINE_TOUR_HISTORIAN.md) |
| **Status** | ✅ Shipped (2026-07-16) |

---

## Architecture Overview

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                              TOUR HISTORIAN                                 │
│                                                                            │
│  user ──► FastAPI /ask ──► ORCHESTRATOR (plain function-calling)           │
│                                  │                                         │
│                                  ▼                                         │
│                            ROUTER (LLM, typed)                             │
│                     sql | rag | clarify | refuse   ── route surfaced in UI │
│                    ┌───────────────┬───────────────┬──────────────┐        │
│         factual/agg│      narrative│ recap/discovery│  causal/OOS  │        │
│                    ▼               ▼               ▼               │        │
│            ┌──────────────┐  ┌──────────────┐  ┌──────────┐        │        │
│            │  SQL TOOL    │  │  RAG TOOL    │  │ REFUSE / │        │        │
│            │ constrained  │  │ Chroma + BM25│  │ CLARIFY  │        │        │
│            │ DuckDB SELECT│  │ + reranker   │  └──────────┘        │        │
│            └──────┬───────┘  └──────┬───────┘                      │        │
│                   │                 │ (chunks carry row IDs)       │        │
│                   ▼                 ▼                              │        │
│            ┌───────────────────────────────────┐                  │        │
│            │  FACTS MODULE (pure fns / DuckDB)  │◄── corpus built from here │
│            │  canonical standings/gaps/jerseys  │                  │        │
│            └──────────────┬────────────────────┘                  │        │
│                           ▼                                        │        │
│            ┌───────────────────────────────────────────────┐      │        │
│            │  GUARDRAILS                                    │◄─────┘        │
│            │  groundedness (every figure ∈ SQL/facts rows)  │               │
│            │  + answerability taxonomy + cross-era policy   │               │
│            └──────────────┬────────────────────────────────┘               │
│                           ▼                                                │
│         grounded answer · row citations · route/tool · why-can/can't        │
│                                                                            │
│  BUILD-TIME:  4 CSVs ─► build_db (stable row IDs) ─► cleaning ─► DuckDB     │
│               DuckDB ─► facts ─► corpus ─► Chroma index (+ BM25)            │
└───────────────────────────────────────────────────────────────────────────┘
```

---

## Components

| Component | Purpose | Technology |
|-----------|---------|------------|
| `build_db` | CSV → DuckDB; assign stable deterministic row IDs before anything else | DuckDB, Python |
| `cleaning` | Enumerated scrape-error rules; each classified patch/exclude/surface | Python (pure) |
| `facts` | Single source of canonical facts (standings, gaps, jersey holders) over DuckDB | DuckDB SQL, Python |
| `db` | Constrained read-only connection factory (no file/extension access, timeout) | DuckDB |
| `tools/sql` | Guarded text-to-SQL; sole authority for facts/numbers/rankings | Anthropic API + DuckDB |
| `router` | Typed classifier `sql\|rag\|clarify\|refuse` | Anthropic API |
| `entity` | Shared alias/nickname/accent/team-history resolution with confidence threshold | Python, rapidfuzz |
| `corpus` | Deterministic narrative chunks generated from `facts` (never re-derived) | Python |
| `tools/rag` | Hybrid retrieval: Chroma (dense) + BM25 (sparse) → RRF → cross-encoder rerank | Chroma, rank-bm25, sentence-transformers |
| `guardrails` | Groundedness check + answerability taxonomy + cross-era policy | Python |
| `orchestrator` (`answer`) | Wire router → tool → guardrails → assembled answer | Python (plain function-calling) |
| `app` | Local FastAPI endpoint + minimal chat UI showing citations/route/why | FastAPI, static HTML/JS |
| `evals` | Golden set + scorer (accuracy, routing, groundedness, recall, refusal) | Python, pytest |

---

## Key Decisions

### Decision 1: SQL is the sole factual authority; RAG is recap + discovery only

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted (OV1) |
| **Date** | 2026-07-15 |

**Context:** The CSVs contain no causality (no tactics, crashes, weather, "why"). RAG over
generated prose can produce a fluent, confident, wrong number.

**Choice:** Any fact/number/ranking in any final answer is sourced from SQL/`facts`. RAG produces
narrative recap and fuzzy discovery; every number in a narrative answer is back-filled from the
`facts` module, not from retrieved prose.

**Rationale:** Makes groundedness enforceable (figures compared to exact rows) and kills the
"confident wrong story" failure.

**Alternatives Rejected:**
1. Let RAG state facts, harden the groundedness checker — rejected: puts all weight on a much
   harder checker for association/ranking/superlatives.

**Consequences:** Narrative answers are structured statistical recaps, not literary stories. The
answerability taxonomy must refuse causal questions.

---

### Decision 2: Separate stores — DuckDB (SQL) + Chroma (vectors) — bridged by stable row IDs

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted (A1) |
| **Date** | 2026-07-15 |

**Context:** Retrieval needs embeddings + keyword; DuckDB is the analytical SQL engine.

**Choice:** DuckDB for SQL; Chroma for dense vectors; BM25 (rank-bm25) in-process for sparse.
Every corpus chunk stores the `row_id`s it derives from. Row IDs are assigned at build time,
before cleaning/corpus/indexing.

**Rationale:** User chose a dedicated vector store. Stable row IDs make the SQL↔Chroma provenance
boundary safe and let citations survive a CSV refetch.

**Alternatives Rejected:**
1. In-process DuckDB `vss`+`fts` — user preferred a dedicated store.

**Consequences:** A sync boundary exists; mitigated by the single `facts` module (Decision 3) and
row-ID provenance. Rebuilds must follow the fixed order (see Data Flow).

---

### Decision 3: One deterministic `facts` module consumed by both SQL formatting and corpus

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted (C1) |
| **Date** | 2026-07-15 |

**Context:** SQL path and corpus both derive the same facts; independent computation can diverge.

**Choice:** Pure functions over DuckDB (`gc_standings(year, gender)`, `winner(year, gender)`,
`time_gap(year, rank)`, `jersey_holder(year, jersey)`, `rider_career(name)`, …) are the only place
facts are computed. The corpus generator narrates their outputs; nothing re-derives them.

**Rationale:** DRY; guarantees narrative text and SQL answers cannot disagree.

**Consequences:** `facts` is the trust anchor and gets dedicated hand-verified fixtures.

---

### Decision 4: Constrained DuckDB connection, not just "reject non-SELECT"

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted (T5) |
| **Date** | 2026-07-15 |

**Context:** A DuckDB `SELECT` can still read files, call functions, or load extensions.

**Choice:** Open the query connection with `enable_external_access=false`, `autoload_known_extensions=false`,
`autoinstall_known_extensions=false`, a `SET statement_timeout`, on a read-only DB handle. Parse
the generated SQL (sqlglot) with an **allowlist** (Pattern 2): permit only `SELECT/UNION/INTERSECT/
EXCEPT` roots, and reject any table not in `{riders, stages}` (+ created views) or any qualified
`catalog.schema` name. The **table allowlist is the primary control** — a query that can only read
`riders`/`stages` cannot read files, regardless of how sqlglot types `read_csv`. A statement
denylist + typed external-function denylist are belt-and-suspenders. Parameterize literals.

**Rationale:** Defense in depth; the tool executes model-generated SQL. The parser guard is a real
layer in its own right, not merely a backstop to `enable_external_access=false` — the engine flag
stops the file read at execution, the allowlist stops it from ever parsing as a valid query.

**Consequences:** A few legitimate exotic queries may be rejected; acceptable for a trust-first
tool. The table allowlist must be updated when new tables/views are added.

---

### Decision 5: Multi-granularity deterministic corpus (resolves DEFINE open question 1)

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-07-15 |

**Context:** DEFINE left the chunking unit open; it drives recall@10.

**Choice:** Generate three chunk types, each with `row_id` provenance: **edition** (one per
year+gender: GC top-N, winner, margin, jersey holders, distance/stage count), **rider-career**
(one per rider: editions ridden, best GC, wins), **stage** (one per year+stage: start/end,
winner, jersey holders). Index all three in one Chroma collection with a `chunk_type` metadata
field for optional filtering.

**Rationale:** "Story of 1989" wants the edition chunk; "riders like X" wants career chunks;
"who won stage 12 in 2003" is SQL but the stage chunk supports fuzzy discovery. Covering all three
maximizes recall across question kinds.

**Alternatives Rejected:**
1. Single edition-level chunk — rejected: weak for rider-centric and stage-centric discovery.

**Consequences:** ~13k rows → a few thousand chunks; trivial to embed once.

---

### Decision 6: Local models pinned via config (resolves DEFINE open question 2)

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-07-15 |

**Context:** DEFINE left embedding + reranker model choice open; P1 requires a local reranker.

**Choice:** Embeddings `BAAI/bge-small-en-v1.5` (384-dim, CPU-fast); reranker
`BAAI/bge-reranker-base` (local cross-encoder) — both via `sentence-transformers`. LLM for
router / SQL-gen / narration via the Anthropic API, model set in config (default a current Claude
model; router may use a smaller/faster Claude than narration). All model IDs live in `config.yaml`.

**Rationale:** Fully local retrieval (zero per-query cost, P1), swappable without code changes.

**Consequences:** First run downloads two small models. The only paid dependency is the Anthropic
API for the three LLM steps.

---

## File Manifest

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 1 | `data/build_db.py` | Create | CSV → DuckDB; assign stable `row_id`; men/women union with `gender` col | @ai-data-engineer | None |
| 2 | `src/tour_historian/cleaning.py` | Create | Enumerated scrape-error rules + classification | @ai-data-engineer | 1 |
| 3 | `src/tour_historian/db.py` | Create | Constrained read-only DuckDB connection factory | @ai-data-engineer | 1 |
| 4 | `src/tour_historian/facts.py` | Create | Deterministic facts (pure fns over DuckDB) | @ai-data-engineer | 2,3 |
| 5 | `src/tour_historian/entity.py` | Create | Alias/nickname/accent/team-history resolution + fuzzy threshold | @python-developer | 3 |
| 6 | `src/tour_historian/tools/sql.py` | Create | Guarded text-to-SQL; sqlglot validation; sole fact authority | @genai-architect | 3,4,5 |
| 7 | `src/tour_historian/router.py` | Create | Typed router `sql\|rag\|clarify\|refuse` | @genai-architect | None |
| 8 | `src/tour_historian/corpus.py` | Create | Multi-granularity deterministic chunks from `facts` | @ai-data-engineer | 4 |
| 9 | `src/tour_historian/index.py` | Create | Build Chroma dense index + BM25 sparse index from corpus | @ai-data-engineer | 8 |
| 10 | `src/tour_historian/tools/rag.py` | Create | Hybrid retrieve (dense+BM25 → RRF) + cross-encoder rerank | @genai-architect | 9 |
| 11 | `src/tour_historian/guardrails.py` | Create | Groundedness + answerability taxonomy + cross-era policy | @genai-architect | 4 |
| 12 | `src/tour_historian/answer.py` | Create | Orchestrator: router → tool → guardrails → assembled answer | @genai-architect | 6,7,10,11 |
| 13 | `src/tour_historian/config.py` | Create | Load `config.yaml`; typed settings | @python-developer | None |
| 14 | `config.yaml` | Create | Model IDs, thresholds, timeouts, paths | @python-developer | None |
| 15 | `src/tour_historian/app.py` | Create | FastAPI `/ask` + serve minimal UI | @genai-architect | 12 |
| 16 | `ui/index.html` | Create | Minimal chat UI: answer, citations, route badge, why-can/can't | @genai-architect | 15 |
| 17 | `evals/golden.jsonl` | Create | 50–100 hand-verified Qs across 4 slices | @test-generator | 4 |
| 18 | `evals/run.py` | Create | Scorer: accuracy, routing, groundedness, recall, refusal | @test-generator | 12,17 |
| 19 | `tests/test_cleaning.py` | Create | One regression fixture per known scrape error | @test-generator | 2 |
| 20 | `tests/test_facts.py` | Create | Hand-verified edition fixtures (1989 margin = 8s, etc.) | @test-generator | 4 |
| 21 | `tests/test_sql_guard.py` | Create | Guard allowlist: UNION + `(SELECT…)` accepted; `read_csv`/qualified table/PRAGMA/SET/ATTACH rejected at parse; timeout | @test-generator | 6 |
| 22 | `tests/test_router.py` | Create | Routing accuracy + adversarial factual→RAG case | @test-generator | 7 |
| 23 | `tests/test_guardrails.py` | Create | Field-bound grounding: distance `2428` stated as seconds → rejected; cited filter-constant year → accepted; causal → refused | @test-generator | 11 |
| 24 | `tests/test_entity.py` | Create | Alias/nickname resolve; below-threshold refuses | @test-generator | 5 |
| 25 | `Makefile` | Create | `make build`, `make eval`, `make serve` | @python-developer | — |
| 26 | `requirements.txt` | Create | Pinned deps | @python-developer | — |

**Total Files:** 26

---

## Agent Assignment Rationale

| Agent | Files Assigned | Why This Agent |
|-------|----------------|----------------|
| @ai-data-engineer | 1,2,3,4,8,9 | RAG pipelines, vector indexing, text-to-SQL data plumbing, DuckDB |
| @genai-architect | 6,7,10,11,12,15,16 | Router/orchestration, hybrid retrieval, guardrails, agentic wiring |
| @python-developer | 5,13,14,25,26 | Clean pure-Python modules, config, build tooling |
| @test-generator | 17–24 | pytest fixtures, golden set, guard/regression tests |

**Agent Discovery:** matched by file purpose (data pipeline vs orchestration vs tests) against
`${CLAUDE_PLUGIN_ROOT}/agents/`. No Chroma-specific specialist exists; vector indexing goes to
@ai-data-engineer (closest: RAG/vector-DB experience).

---

## Code Patterns

### Pattern 1: Constrained read-only DuckDB connection (Decision 4)

```python
# src/tour_historian/db.py
import duckdb

def open_query_conn(db_path: str, timeout_s: float = 5.0) -> duckdb.DuckDBPyConnection:
    """Read-only connection with external access and extension autoloading OFF."""
    conn = duckdb.connect(
        db_path,
        read_only=True,
        config={
            "enable_external_access": "false",
            "autoload_known_extensions": "false",
            "autoinstall_known_extensions": "false",
        },
    )
    conn.execute(f"SET statement_timeout = '{int(timeout_s * 1000)}ms'")
    return conn
```

### Pattern 2: SQL guard via sqlglot — allowlist (Decision 4)

> Hardened after a `/codex` consult. The old denylist had two defects: (a)
> `isinstance(parsed[0], exp.Select)` is False for `SELECT … UNION SELECT …` (top node is
> `exp.Union`) and for parenthesized `(SELECT …)`, wrongly rejecting legit queries; (b)
> `read_csv`/`read_parquet`/`glob` parse as **typed** nodes (`exp.ReadCSV`, `exp.ReadParquet`,
> `exp.Glob`), not `exp.Anonymous`, so the function ban never saw them. The **table allowlist**
> below is the primary control and is robust regardless of sqlglot's node typing: a query that can
> only touch `riders`/`stages` cannot read files. (Verify the external-func node classes with one
> sqlglot probe during Build.)

```python
# src/tour_historian/tools/sql.py
import sqlglot
from sqlglot import exp

def _classes(*names):  # tolerate sqlglot version drift in node names
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))

_QUERY_ROOTS = _classes("Select", "Union", "Intersect", "Except")
_BANNED_STMTS = _classes("Insert", "Update", "Delete", "Create", "Drop", "Alter",
                         "Command", "Pragma", "Set", "Copy", "Attach", "Detach",
                         "Export", "Install", "Load")
_EXTERNAL_FUNC_CLASSES = _classes("ReadCSV", "ReadParquet", "ReadJSON", "Glob")
_BANNED_FUNC_NAMES = {"read_csv", "read_csv_auto", "read_parquet", "read_json",
                      "read_json_auto", "read_ndjson", "glob", "install", "load"}
_ALLOWED_TABLES = {"riders", "stages"}   # + any views actually created at build time

def _unwrap(node):
    while isinstance(node, exp.Paren):
        node = node.this
    return node.this if isinstance(node, exp.Subquery) else node

def assert_safe_select(sql: str, strict_functions: bool = False) -> None:
    parsed = sqlglot.parse(sql, read="duckdb")
    if len(parsed) != 1:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = _unwrap(parsed[0])
    if not isinstance(tree, _QUERY_ROOTS):
        raise UnsafeSQL("only SELECT / UNION / INTERSECT / EXCEPT queries are allowed")
    for node in tree.walk():
        if isinstance(node, _BANNED_STMTS) or isinstance(node, _EXTERNAL_FUNC_CLASSES):
            raise UnsafeSQL(f"not permitted: {type(node).__name__}")
        if isinstance(node, exp.Func) and node.sql_name().lower() in _BANNED_FUNC_NAMES:
            raise UnsafeSQL(f"function not permitted: {node.sql_name()}")
        if isinstance(node, exp.Table):
            if node.db or node.catalog:                       # reject catalog.schema.tbl
                raise UnsafeSQL("qualified table names not permitted")
            if node.name.lower() not in _ALLOWED_TABLES:      # primary control
                raise UnsafeSQL(f"table not permitted: {node.name}")
# strict_functions (config, default off) would additionally allowlist scalar/agg
# function names. Left off by default: it over-rejects legit DuckDB funcs in
# model-generated SQL. The table allowlist already blocks read_csv(...) in FROM.
```

### Pattern 3: Facts module — the single source of truth (Decision 3)

```python
# src/tour_historian/facts.py — pure, deterministic, the ONLY place facts are computed
from dataclasses import dataclass

@dataclass(frozen=True)
class GCRow:
    row_id: str; rank: int; rider: str; team: str | None
    total_seconds: int; gap_seconds: int

def gc_standings(conn, year: int, gender: str, top: int = 10) -> list[GCRow]:
    rows = conn.execute(
        """SELECT row_id, Rank, Rider, Team, TotalSeconds, GapSeconds
           FROM riders
           WHERE Year = ? AND gender = ? AND ResultType = 'time'
           ORDER BY Rank LIMIT ?""",
        [year, gender, top]).fetchall()
    return [GCRow(*r) for r in rows]

def winning_margin_seconds(conn, year: int, gender: str) -> int | None:
    row = conn.execute(
        """SELECT GapSeconds FROM riders
           WHERE Year=? AND gender=? AND ResultType='time' AND Rank=2""",
        [year, gender]).fetchone()
    return row[0] if row else None
```

### Pattern 4: Hybrid retrieval — RRF fusion then rerank (Decision 6)

```python
# src/tour_historian/tools/rag.py
def hybrid_search(query, dense_ids, bm25_ids, reranker, corpus, k=10, rrf_k=60):
    scores = {}
    for rank, cid in enumerate(dense_ids):
        scores[cid] = scores.get(cid, 0) + 1 / (rrf_k + rank)
    for rank, cid in enumerate(bm25_ids):
        scores[cid] = scores.get(cid, 0) + 1 / (rrf_k + rank)
    fused = sorted(scores, key=scores.get, reverse=True)[: k * 3]
    pairs = [(query, corpus[cid].text) for cid in fused]
    reranked = sorted(zip(fused, reranker.predict(pairs)),
                      key=lambda x: x[1], reverse=True)
    return [cid for cid, _ in reranked[:k]]   # chunks carry row_id provenance
```

### Pattern 5: Groundedness — every figure resolves to a cited field (Decision 1)

> Hardened after a `/codex` consult. Naive numeric set-membership was **broken**: a wrong number
> passes whenever *any* row contains that digit string (answer "won by 2,428 seconds" passes
> because `2428` was the distance), and a correct answer citing a SQL filter constant not in the
> returned rows (e.g. the year `1989`) wrongly fails. The gate must bind each number to a specific
> field's value **and** unit/role — which is what "every figure traces to a row" (Decision 1 / OV1)
> actually means.

```python
# src/tour_historian/guardrails.py
import re
from dataclasses import dataclass

@dataclass(frozen=True)
class Field:            # one per SQL/facts cell handed to the narrator
    value: float; unit: str; role: str    # e.g. 8, "seconds", "winning_margin"

_CITED = re.compile(r"([\d,\.':]+)\s*(?:\w+\s*)?\[([a-zA-Z0-9_.]+)\]")  # "8 seconds [r1.margin]"

def grounded(answer_text: str, fields: dict[str, Field],
             free_numbers: set[str]) -> bool:
    """fields: citation_id -> Field (from SQL/facts). free_numbers: filter constants
    captured from the SQL AST + declared COUNT/SUM/RANK results, allowed uncited."""
    for raw, cid in _CITED.findall(answer_text):
        f = fields.get(cid)
        if f is None or _norm(raw) != _norm_value(f.value, f.unit):
            return False                      # cited but wrong value/unit/field
    # any number lacking a citation must be an allowed free number, else fail
    for m in _NUM.findall(_strip_citations(answer_text)):
        if _norm(m) not in free_numbers:
            return False
    return True
# _norm / _norm_value must handle: thousands/decimal/apostrophe separators, leading
# zeros, ordinals, percentages, "8s" vs "8 seconds", "0:08" and "H:MM:SS" vs total seconds.
# Global numeric set-membership survives only as a lint, never the gate.
```

### Pattern 6: Configuration structure

```yaml
# config.yaml
db_path: "data/tour.duckdb"
chroma_path: "data/chroma"
models:
  embedding: "BAAI/bge-small-en-v1.5"
  reranker: "BAAI/bge-reranker-base"
  llm_router: "claude-haiku-4-5-20251001"   # fast, cheap classification
  llm_sql: "claude-sonnet-5"
  llm_narrate: "claude-sonnet-5"
retrieval: { top_k: 10, rrf_k: 60 }
entity: { fuzzy_threshold: 0.85 }
sql: { statement_timeout_s: 5.0 }
jersey_intro: { green: 1953, polka: 1975, white: 1975 }   # answerability
era_breaks: [1915, 1919, 1940, 1947, 2022]                # war gaps, women start
eval_thresholds:
  sql_accuracy: 0.95
  groundedness: 1.0
  routing_accuracy: 0.90
  recall_at_10: 0.80
  refusal_rate: 0.95
```

---

## Data Flow

```text
BUILD (make build) — fixed order, or the index rebuilds repeatedly:
1. build_db.py: 4 CSVs → DuckDB; assign stable row_id; union men/women with gender column
   │
   ▼
2. cleaning.py: apply enumerated rules (strip "TDF YYYY ***" teams → null; drop/flag numeric
   ResultType rows; mark no-results as non-finishers; null jersey cols before intro year)
   │
   ▼
3. facts.py available (pure fns over cleaned DuckDB)
   │
   ▼
4. corpus.py: generate edition/career/stage chunks from facts (each with row_id provenance)
   │
   ▼
5. index.py: embed chunks → Chroma; build BM25 over same chunks

QUERY (POST /ask):
1. router(question) → {sql | rag | clarify | refuse}
   │
   ├─ sql   → tools/sql: entity-resolve names → generate SQL → assert_safe_select → execute
   │          → collect result rows + their numbers as allowed set
   ├─ rag   → tools/rag: hybrid_search → chunks → back-fill every number from facts (row_ids)
   ├─ clarify → ask a targeted question
   └─ refuse  → "I don't have that" (+ why)
   │
   ▼
2. guardrails: groundedness(answer, allowed_numbers) + answerability + cross-era policy
   │  (fail → refuse or strip-to-grounded, never emit ungrounded fact)
   ▼
3. assemble answer: text + row citations + route badge + why-can/can't  → UI
```

---

## Integration Points

| External System | Integration Type | Authentication |
|-----------------|-----------------|----------------|
| Anthropic API (router, SQL-gen, narration) | HTTPS SDK | `ANTHROPIC_API_KEY` env var |
| Hugging Face model hub (first-run download of embed + reranker) | Local cache | None (public models) |
| LeTourDataSet CSVs | Local files via `data/fetch_data.py` | None |

---

## Testing Strategy

| Test Type | Scope | Files | Tools | Coverage Goal |
|-----------|-------|-------|-------|---------------|
| Unit | cleaning rules (per known error) | `test_cleaning.py` | pytest | one fixture per rule |
| Unit | facts (hand-verified editions) | `test_facts.py` | pytest | trust-anchor editions |
| Unit | SQL guards fire | `test_sql_guard.py` | pytest | every banned form |
| Unit | entity resolution | `test_entity.py` | pytest | alias + below-threshold refuse |
| Component | router accuracy + factual→RAG | `test_router.py` | pytest | ≥90%, adversarial case |
| Component | groundedness + causal refusal | `test_guardrails.py` | pytest | wrong-number flagged |
| Eval | full golden set, per-slice scores | `evals/run.py` | pytest + Anthropic | meets `eval_thresholds` |
| E2E (manual) | UI factual + causal | — | browser | AT-001, AT-003 visibly pass |

---

## Error Handling

| Error Type | Handling Strategy | Retry? |
|------------|-------------------|--------|
| Generated SQL unsafe (guard trips) | Reject, ask model to regenerate once with the error | Yes (1x) |
| Generated SQL invalid for DuckDB dialect | Feed executor error back for one self-correction | Yes (1x) |
| SQL timeout | Abort query, return "query too expensive" refusal | No |
| Number fails field-bound grounding (wrong value/unit, or uncited + not a free constant) | Guardrails fail → strip to grounded facts or refuse | No |
| Entity below fuzzy threshold | Clarify ("did you mean …?") or refuse, never mismap | No |
| Causal/out-of-scope question | Answerability taxonomy → refuse with reason | No |
| Retrieval returns nothing | Refuse ("I don't have that") | No |
| Anthropic API error | Surface a clean error to UI; no partial fact emitted | No |

---

## Configuration

| Config Key | Type | Default | Description |
|------------|------|---------|-------------|
| `models.embedding` | string | `BAAI/bge-small-en-v1.5` | Local dense embedder |
| `models.reranker` | string | `BAAI/bge-reranker-base` | Local cross-encoder |
| `models.llm_router` | string | `claude-haiku-4-5-20251001` | Fast router LLM |
| `retrieval.top_k` | int | `10` | Final chunks after rerank |
| `entity.fuzzy_threshold` | float | `0.85` | Below this → clarify/refuse |
| `sql.statement_timeout_s` | float | `5.0` | DuckDB statement timeout |
| `eval_thresholds.*` | float | strict bar | Gating thresholds for `make eval` |

---

## Security Considerations

- Model-generated SQL runs on a read-only DuckDB handle with external access and extension
  autoloading disabled; sqlglot allowlist blocks file-reading table functions and non-SELECT.
- No secrets beyond `ANTHROPIC_API_KEY` (env var, never logged). Local-only; no network listener
  beyond localhost FastAPI.
- Corpus and answers contain only public sporting records; no PII risk beyond rider names.

---

## Observability

| Aspect | Implementation |
|--------|----------------|
| Logging | Structured JSON per request: route, tool, SQL run, row_ids cited, grounded pass/fail, latency |
| Metrics | `evals/run.py` prints the metrics table (accuracy, routing, groundedness, recall, refusal) |
| Tracing | Lightweight per-request trace object surfaced in the UI (route badge + why); no external tracer (Langfuse cut per scope) |

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-07-15 | design-agent | Initial design from DEFINE_TOUR_HISTORIAN.md; resolved both open questions (multi-granularity chunking, local model pins) |
| 1.1 | 2026-07-16 | design-agent | Hardened Pattern 2 (SQL guard → table allowlist) and Pattern 5 (groundedness → field-bound citations) after `/codex` consult; updated Decision 4, error handling, and test 21/23 |

---

## Next Step

**Ready for:** `/build .claude/sdd/features/DESIGN_TOUR_HISTORIAN.md`
