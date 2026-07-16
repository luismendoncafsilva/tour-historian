"""Orchestrator (plain function-calling): route -> tool -> guardrails -> answer.

Factual answers are formatted deterministically from SQL result rows (grounded by
construction). Narrative answers are narrated from retrieved chunks and must pass
the field-bound groundedness gate or they are refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import facts, guardrails, router
from .db import open_query_conn
from .tools import sql as sqltool


@dataclass
class Answer:
    text: str
    route: str
    refused: bool = False
    citations: list[str] = field(default_factory=list)
    caveat: str | None = None
    why: str = ""
    sql: str | None = None


def _format_sql(question: str, res: sqltool.SqlResult) -> Answer:
    if not res.rows:
        return Answer("No rows matched — the data doesn't contain that.", "sql",
                      refused=True, why="empty result", sql=res.sql)
    citations = []
    if "row_id" in res.columns:
        ci = res.columns.index("row_id")
        citations = [r[ci] for r in res.rows[:20] if r[ci]]
    lines = [" | ".join(res.columns)]
    lines += [" | ".join("" if v is None else str(v) for v in r) for r in res.rows[:20]]
    return Answer("\n".join(lines), "sql", citations=citations,
                  why="answered from SQL over riders/stages", sql=res.sql)


def _rag_fields(chunks) -> tuple[dict, set[str]]:
    """Citation fields for the headline edition figures (strict value+unit check) plus
    the free-number set: every number that appears verbatim in a RETRIEVED chunk. The
    corpus is deterministically generated from facts, so a number present in a retrieved
    chunk is grounded; a number in NO retrieved chunk (a hallucination) still fails. This
    is consistent with OV1 — RAG is recap/discovery, not the factual authority."""
    fields: dict = {}
    free: set[str] = {str(i) for i in range(1, 11)}
    for c in chunks:
        free.update(guardrails._NUM.findall(guardrails._strip_citations(c.text)))
    conn = open_query_conn()
    try:
        seen = set()
        for c in chunks:
            if c.year is None or (c.year, c.gender) in seen:
                continue
            seen.add((c.year, c.gender))
            free.add(str(c.year))
            fields.update(facts.edition_fields(facts.edition_summary(conn, c.year, c.gender)))
    finally:
        conn.close()
    return fields, free


def answer(question: str) -> Answer:
    # 1. Deterministic answerability gate (causal / out-of-scope -> refuse).
    refusal = guardrails.check_answerable(question)
    if refusal:
        return Answer(refusal, "refuse", refused=True, why="answerability taxonomy")

    caveat = guardrails.cross_era_caveat(question)

    # 2. Single-shot route.
    decision = router.route(question)

    if decision.route == "refuse":
        return Answer("That's outside what this data covers (Tour de France results "
                      "and stages only).", "refuse", refused=True, why=decision.reason)

    if decision.route == "clarify":
        return Answer("Could you clarify — which year, and men's or women's race?",
                      "clarify", why=decision.reason)

    if decision.route == "sql":
        res = sqltool.run_sql(question)
        ans = _format_sql(question, res)
        ans.caveat = caveat
        return ans

    # 3. rag: retrieve -> narrate -> field-bound groundedness gate.
    from .tools import rag as ragtool

    chunks = ragtool.retrieve(question)
    if not chunks:
        return Answer("I don't have that.", "rag", refused=True, why="no chunks retrieved")
    text = ragtool.narrate(question, chunks)
    fields, free = _rag_fields(chunks)
    if not guardrails.grounded(text, fields, free):
        return Answer("I can't answer that with grounded figures.", "rag",
                      refused=True, why="failed groundedness gate")
    citations = [rid for c in chunks for rid in c.row_ids]
    return Answer(text, "rag", citations=citations[:20], caveat=caveat,
                  why="narrated from retrieved chunks, grounded")
