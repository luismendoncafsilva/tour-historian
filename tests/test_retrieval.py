"""T3 verification: hybrid retrieval — facts stay deterministic, KB is semantic."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from tdf_analyst.data import load_stage  # noqa: E402
from tdf_analyst.judge import Judge  # noqa: E402
from tdf_analyst.retrieval import KBRetriever, gather, load_kb, packet_block  # noqa: E402
from tdf_analyst.schemas import ClaimLabel  # noqa: E402


@pytest.fixture(scope="module")
def retriever():
    return KBRetriever()  # builds the chroma index once for the module


@pytest.fixture()
def stage():
    return load_stage("tdf2024-s14")


def test_kb_loads_with_unique_ids():
    chunks = load_kb()
    assert len(chunks) >= 6
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(c.id.startswith("kb_") for c in chunks)


def test_semantic_query_finds_relevant_chunk(retriever):
    hits = retriever.query("attack on the final climb of a summit finish", k=3)
    assert len(hits) == 3
    assert any(c.id in ("kb_summit_finish", "kb_softening_climbs", "kb_pogacar_style")
               for c in hits)


def test_hard_facts_never_come_from_vector_store(stage, retriever):
    """The credibility-critical invariant: fact lookup is exact, not semantic."""
    packet = gather(stage, "who won the stage and by how much", retriever=retriever)
    # facts in the packet are the stage's keyed facts, byte-identical, all of them
    assert [f.id for f in packet.stage.facts] == [f.id for f in stage.facts]
    assert packet.stage.fact("stage_winner").value == "Tadej Pogačar"
    # KB chunks are clearly separated and never carry fact keys
    assert all(c.id.startswith("kb_") for c in packet.kb_chunks)


def test_packet_block_renders_both_layers(stage, retriever):
    packet = gather(stage, "breakaway tactics", retriever=retriever, k=2)
    block = packet_block(packet)
    assert "KNOWN FACTS" in block and "BACKGROUND KNOWLEDGE" in block
    assert "[f_winner]" in block
    assert any(f"[{c.id}]" in block for c in packet.kb_chunks)


def test_judge_accepts_kb_citation_via_packet(stage, retriever):
    packet = gather(stage, "gc defending tactics", retriever=retriever, k=3)
    kb_id = packet.kb_chunks[0].id
    payload = json.dumps({"label": "reasonable_inference", "cited_fact_id": kb_id,
                          "rationale": "grounded in KB"})
    judge = Judge(call_fn=lambda s, u: payload, use_cache=False)
    result = judge.judge_sentence("A tactical read.", stage, packet=packet)
    assert result.label == ClaimLabel.REASONABLE_INFERENCE
    assert result.cited_fact_id == kb_id


def test_judge_rejects_phantom_kb_citation(stage, retriever):
    packet = gather(stage, "gc defending tactics", retriever=retriever, k=2)
    payload = json.dumps({"label": "reasonable_inference",
                          "cited_fact_id": "kb_not_retrieved_or_real",
                          "rationale": "phantom"})
    judge = Judge(call_fn=lambda s, u: payload, use_cache=False)
    result = judge.judge_sentence("A tactical read.", stage, packet=packet)
    assert result.label == ClaimLabel.SPECULATIVE  # downgraded
