"""Hybrid retrieval — the load-bearing split from the eng review (finding 4):

- HARD FACTS never touch the vector store. They come from the stage's keyed fact
  store (`Stage.fact()` / `Stage.facts`) with exact ids and authority-resolved
  conflicts, so a hard-fact citation can never point at a similar-but-wrong chunk.
- The VECTOR STORE serves only the fuzzy tactics/rider knowledge base, where
  semantic similarity is the right tool.

`gather()` assembles a SourcePacket: all stage facts (small, always complete) plus
the top-k semantically relevant KB chunks. Both are citable; KB chunks carry
GENERAL_KB authority (lowest) per the source hierarchy.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from .data import REPO_ROOT
from .schemas import Stage

KB_PATH = REPO_ROOT / "data" / "kb" / "tactics.jsonl"
_CHROMA_DIR = REPO_ROOT / ".chroma"  # gitignored; rebuilt on demand
_COLLECTION = "tactics_kb"


class KBChunk(BaseModel):
    id: str
    tags: list[str] = Field(default_factory=list)
    text: str


class SourcePacket(BaseModel):
    """Everything the writer may ground a sentence in, with citable ids."""

    stage: Stage
    kb_chunks: list[KBChunk] = Field(default_factory=list)

    def citable_ids(self) -> set[str]:
        return {f.id for f in self.stage.facts} | {c.id for c in self.kb_chunks}


def load_kb(path: Path | None = None) -> list[KBChunk]:
    path = path or KB_PATH
    return [KBChunk.model_validate_json(line)
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class KBRetriever:
    """Vector store over the tactics/rider KB only (chroma, default local embedder)."""

    def __init__(self, chunks: list[KBChunk] | None = None):
        import chromadb  # lazy: tests that never retrieve don't pay the import

        self.chunks = chunks if chunks is not None else load_kb()
        client = chromadb.PersistentClient(path=str(_CHROMA_DIR))
        self._col = client.get_or_create_collection(_COLLECTION)
        self._sync()

    def _sync(self) -> None:
        """Idempotent index build: upsert every chunk (tiny corpus, cheap)."""
        self._col.upsert(
            ids=[c.id for c in self.chunks],
            documents=[c.text for c in self.chunks],
            metadatas=[{"tags": ",".join(c.tags)} for c in self.chunks],
        )

    def query(self, text: str, k: int = 3) -> list[KBChunk]:
        result = self._col.query(query_texts=[text], n_results=min(k, len(self.chunks)))
        by_id = {c.id: c for c in self.chunks}
        return [by_id[cid] for cid in result["ids"][0] if cid in by_id]


def gather(stage: Stage, query: str, retriever: KBRetriever | None = None,
           k: int = 3) -> SourcePacket:
    """Build the source packet: keyed facts (always, all) + semantic KB (top-k)."""
    retriever = retriever or KBRetriever()
    return SourcePacket(stage=stage, kb_chunks=retriever.query(query, k=k))


def packet_block(packet: SourcePacket) -> str:
    """Render the packet as the citable-context block for prompts."""
    stage = packet.stage
    lines = [f"STAGE: {stage.name} ({stage.profile}, {stage.distance_km} km)"]
    lines.append(f"START LIST: {', '.join(stage.start_list)}")
    lines.append("KNOWN FACTS (authoritative — cite by id):")
    for f in stage.facts:
        detail = f" — {f.detail}" if f.detail else ""
        lines.append(f"- [{f.id}] {f.key} = {f.value}{detail}")
    if packet.kb_chunks:
        lines.append("BACKGROUND KNOWLEDGE (general cycling context, lowest authority — cite by id):")
        for c in packet.kb_chunks:
            lines.append(f"- [{c.id}] {c.text}")
    return "\n".join(lines)
