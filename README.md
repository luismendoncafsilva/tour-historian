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

## Status

Scaffolding + data model in place. Build order is verifier-first: prove the
sentence-verifier against a hand-labeled gold set **before** building the writer/agent.
See [PLAN.md](PLAN.md) → "Build order".
