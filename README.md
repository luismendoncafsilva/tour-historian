# AI Cycling Analyst

A source-grounded Tour de France tactical-analysis engine. Given a finished stage's
structured data, it generates a post-race tactical analysis in which **every sentence is
verified against a real source** — unsupported sentences are flagged, not hidden — and
reports a **measured grounding score** plus a separate **insight score** so the engine
can't win by saying nothing.

The grounding engine is the point; the analysis is how it's demonstrated. See
[PLAN.md](PLAN.md) for the full design, decisions, and build order.

## Core loop

```
structured stage context
  -> gather (retrieve facts + KB)
  -> write   (tactical analysis, one claim per sentence)
  -> critic  (verify each sentence vs its cited source; rewrite/cut unsupported)
  -> finalize (grounding x insight score + critic-off/on baseline)
```

Hard facts (results, GC, route) come from a **deterministic keyed store** with exact
citations. A **vector store** handles only the fuzzy tactics/rider knowledge base.

## The label taxonomy

Every sentence is judged into one of four labels:

| Label | Grounded? | Meaning |
|-------|-----------|---------|
| `directly_supported` | yes | restates / entailed by a fact |
| `reasonable_inference` | yes | goes beyond facts but defensibly follows (this is *insight*) |
| `speculative` | no | not supported by available facts |
| `contradicted` | no | conflicts with a fact (worst case) |

- **Grounding pass rate** = share of sentences that are `directly_supported` or `reasonable_inference`.
- **Insight** = share of *grounded* sentences that are `reasonable_inference` (real tactical reads, not restatement).

## Setup

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows
pip install -r requirements.txt
cp .env.example .env   # then fill in keys (rotate the leaked ones first)
```

## Results (stage tdf2024-s14, measured)

| metric | number |
|---|---|
| Verifier agreement vs hand-labeled gold set (held-out, scored once) | **8/8 = 100%** (bar: 80%) |
| Grounding pass rate, critic OFF (baseline) | 89% |
| Grounding pass rate, critic ON | **100%** (+11%) |
| Rewrites needed | 1 (the critic caught an unsupported causal claim and forced a fix) |

Regenerate everything end-to-end:

```bash
python eval/run_baseline.py            # both arms + reports/tdf2024-s14.md
python eval/run_verifier_eval.py --split tune   # verifier eval (iterate freely)
pytest tests/ -q                        # 31 tests, no API (judge stubbed + fixtures)
```

Reruns are deterministic and free: every model response is cached as a committed
fixture in `eval/fixtures/` (sampling params are removed on current Claude models,
so the cache — not temperature — is the reproducibility mechanism).

## Architecture

- `src/tdf_analyst/schemas.py` — authority-ranked sources, keyed facts, 4-label taxonomy,
  derived grounding + insight metrics (one definition of "the number")
- `src/tdf_analyst/retrieval.py` — hybrid: **facts are keyed lookups (never semantic)**;
  the chroma vector store serves only the tactics/rider KB
- `src/tdf_analyst/deterministic.py` + `judge.py` + `verify.py` — the sentence-verifier:
  conservative rules first, schema-constrained Claude judge for interpretive claims;
  phantom citations are downgraded, never trusted
- `src/tdf_analyst/graph.py` — LangGraph `gather → write → critic → finalize`, rewrites
  capped at 2, flag-and-ship on exhaustion (low-confidence banner, nothing hidden)
- `src/tdf_analyst/tracing.py` — thin Langfuse spans per node (tracing only, no-op
  without keys)
- `eval/` — gold set (tune/holdout split), verifier eval, baseline harness, fixtures

See [PLAN.md](PLAN.md) for the full eng-reviewed plan and decision log.
