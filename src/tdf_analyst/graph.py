"""The agent graph: gather -> write -> critic -> (rewrite <=cap) -> finalize.

Control flow implements eng-review decision 4 exactly:
- critic verifies every sentence against the source packet;
- unsupported sentences trigger a rewrite, capped at MAX_REWRITES;
- on exhaustion the analysis SHIPS with flags + a low-confidence marker —
  never an infinite loop, never a silent drop, never a fabrication.

The graph runs on LangGraph; nodes are traced via the thin Langfuse layer.
critic_enabled=False (the T6 baseline) runs write-once + score-once, no rewrites.
"""

from __future__ import annotations

from typing import Callable, Optional, TypedDict

from langgraph.graph import END, StateGraph

from .data import load_stage
from .judge import Judge
from .retrieval import KBRetriever, SourcePacket, gather
from .schemas import AnalysisResult
from .tracing import traced
from .verify import verify_analysis
from .writer import write_analysis

MAX_REWRITES = 2  # rewrite cap (initial write + up to 2 rewrites)


class PipelineState(TypedDict, total=False):
    stage_id: str
    query: str
    packet: SourcePacket
    draft: str
    result: AnalysisResult
    rewrites: int
    critic_enabled: bool
    max_rewrites: int
    # injectables (tests / model swaps)
    judge: Judge
    writer_call_fn: Optional[Callable[[str, str], str]]
    retriever: Optional[KBRetriever]
    use_cache: bool


# ------------------------------- nodes --------------------------------- #
@traced("gather")
def node_gather(state: PipelineState) -> dict:
    stage = load_stage(state["stage_id"])
    query = state.get("query") or f"tactical analysis of {stage.name}"
    packet = gather(stage, query, retriever=state.get("retriever"))
    return {"packet": packet, "query": query}


@traced("write")
def node_write(state: PipelineState) -> dict:
    packet = state["packet"]
    result: Optional[AnalysisResult] = state.get("result")
    flagged = result.flagged if result is not None else None
    draft = write_analysis(
        packet,
        flagged=flagged or None,
        previous_draft=state.get("draft"),
        call_fn=state.get("writer_call_fn"),
        use_cache=state.get("use_cache", True),
    )
    rewrites = state.get("rewrites", -1) + 1  # first write lands on 0
    return {"draft": draft, "rewrites": rewrites}


@traced("critic")
def node_critic(state: PipelineState) -> dict:
    packet = state["packet"]
    result = verify_analysis(
        state["draft"], packet.stage,
        judge=state.get("judge"),
        critic_enabled=state.get("critic_enabled", True),
        packet=packet,
    )
    result.rewrite_rounds = state.get("rewrites", 0)
    return {"result": result}


@traced("finalize")
def node_finalize(state: PipelineState) -> dict:
    result = state["result"]
    # Flag-and-ship: rewrites exhausted with unsupported sentences remaining.
    if result.flagged and state.get("critic_enabled", True):
        result.low_confidence = True
    return {"result": result}


def route_after_critic(state: PipelineState) -> str:
    result = state["result"]
    if not state.get("critic_enabled", True):
        return "finalize"                      # baseline: score once, never rewrite
    if not result.flagged:
        return "finalize"                      # fully grounded
    if state.get("rewrites", 0) >= state.get("max_rewrites", MAX_REWRITES):
        return "finalize"                      # cap hit -> flag-and-ship
    return "write"                             # rewrite with critic feedback


# ------------------------------- graph --------------------------------- #
def build_graph():
    g = StateGraph(PipelineState)
    g.add_node("gather", node_gather)
    g.add_node("write", node_write)
    g.add_node("critic", node_critic)
    g.add_node("finalize", node_finalize)

    g.set_entry_point("gather")
    g.add_edge("gather", "write")
    g.add_edge("write", "critic")
    g.add_conditional_edges("critic", route_after_critic,
                            {"write": "write", "finalize": "finalize"})
    g.add_edge("finalize", END)
    return g.compile()


def run_pipeline(stage_id: str,
                 critic_enabled: bool = True,
                 max_rewrites: int = MAX_REWRITES,
                 judge: Optional[Judge] = None,
                 writer_call_fn: Optional[Callable[[str, str], str]] = None,
                 retriever: Optional[KBRetriever] = None,
                 use_cache: bool = True) -> AnalysisResult:
    """Run the full pipeline for one stage and return the verified analysis."""
    app = build_graph()
    final_state = app.invoke({
        "stage_id": stage_id,
        "critic_enabled": critic_enabled,
        "max_rewrites": max_rewrites,
        "judge": judge or Judge(use_cache=use_cache),
        "writer_call_fn": writer_call_fn,
        "retriever": retriever,
        "use_cache": use_cache,
    })
    return final_state["result"]
