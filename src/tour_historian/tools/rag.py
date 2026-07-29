"""Hybrid retrieval (Chroma dense + BM25 sparse -> RRF -> local cross-encoder rerank)
and grounded narration. RAG is recap + discovery only, never factual authority.
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass
from functools import lru_cache

from ..config import load_config
from ..corpus import Chunk
from ..errors import IndexNotBuiltError, LLMError
from ..index import _tokenize


@dataclass
class _Index:
    collection: object
    embedder: object
    reranker: object
    bm25: object
    chunks: list[Chunk]
    by_id: dict[str, Chunk]


@lru_cache(maxsize=1)
def _load() -> _Index:
    import chromadb
    from sentence_transformers import CrossEncoder, SentenceTransformer

    cfg = load_config()
    chroma_path = cfg.path("chroma_path")
    bm25_path = chroma_path / "bm25.pkl"
    client = chromadb.PersistentClient(path=str(chroma_path))
    try:
        coll = client.get_collection("tour")
    except Exception as e:  # noqa: BLE001 - chroma's not-found type varies by version
        raise IndexNotBuiltError(
            f"Chroma collection 'tour' not available at {chroma_path} "
            f"({type(e).__name__}: {e}) — run `make index`."
        ) from e
    try:
        with bm25_path.open("rb") as f:
            blob = pickle.load(f)
        chunks: list[Chunk] = blob["chunks"]
        bm25 = blob["bm25"]
    except (OSError, pickle.UnpicklingError, EOFError, KeyError) as e:
        raise IndexNotBuiltError(
            f"BM25 index at {bm25_path} is missing or unreadable "
            f"({type(e).__name__}: {e}) — run `make index`."
        ) from e
    return _Index(
        collection=coll,
        embedder=SentenceTransformer(cfg.models.embedding),
        reranker=CrossEncoder(cfg.models.reranker),
        bm25=bm25,
        chunks=chunks,
        by_id={c.id: c for c in chunks},
    )


def _rrf(dense_ids: list[str], sparse_ids: list[str], rrf_k: int) -> list[str]:
    scores: dict[str, float] = {}
    for rank, cid in enumerate(dense_ids):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
    for rank, cid in enumerate(sparse_ids):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
    return sorted(scores, key=lambda c: scores[c], reverse=True)


def retrieve(query: str, k: int | None = None) -> list[Chunk]:
    cfg = load_config()
    k = cfg.retrieval.top_k if k is None else k
    idx = _load()
    pool = k * cfg.retrieval.candidate_multiplier

    q_emb = idx.embedder.encode([query])[0].tolist()
    dense = idx.collection.query(query_embeddings=[q_emb], n_results=pool)["ids"][0]

    scored = idx.bm25.get_scores(_tokenize(query))
    ranked = sorted(range(len(scored)), key=lambda i: scored[i], reverse=True)[:pool]
    sparse = [idx.chunks[i].id for i in ranked]

    # A Chroma id with no chunk means the two indexes were built from different
    # corpora; skip it rather than raising a bare KeyError mid-request.
    fused = [cid for cid in _rrf(dense, sparse, cfg.retrieval.rrf_k)[:pool] if cid in idx.by_id]
    if not fused:
        return []
    pairs = [(query, idx.by_id[cid].text) for cid in fused]
    rerank_scores = idx.reranker.predict(pairs)
    reranked = sorted(zip(fused, rerank_scores), key=lambda x: x[1], reverse=True)
    return [idx.by_id[cid] for cid, _ in reranked[:k]]


_SYSTEM = (
    "You write a short factual recap from the provided chunks ONLY.\n"
    "HARD RULE: whenever you state a number, copy it together with the [citation] tag that "
    "follows it in the chunk, verbatim. Example chunk: 'Winning margin 8 seconds "
    "[e1989M.margin_seconds].' -> you write: 'the winning margin was 8 seconds "
    "[e1989M.margin_seconds]'. A number without its [tag] will be rejected, so never drop the "
    "tag and never state a number that has no tag in the chunks. Rider/team/place names need no "
    "tag. Do NOT invent numbers, causes, tactics, or outcomes. If the chunks don't answer the "
    "question, say so plainly (with no numbers)."
)


def narrate(question: str, chunks: list[Chunk]) -> str:
    import anthropic

    cfg = load_config()
    client = anthropic.Anthropic(api_key=cfg.require_anthropic_api_key())
    context = "\n".join(f"- {c.text}" for c in chunks)
    try:
        msg = client.messages.create(
            model=cfg.models.llm_narrate, max_tokens=400, system=_SYSTEM,
            messages=[{"role": "user",
                       "content": f"Question: {question}\n\nChunks:\n{context}"}],
        )
    except anthropic.AnthropicError as e:
        raise LLMError(f"narration call failed: {type(e).__name__}: {e}") from e

    from ..llm import text_of
    return text_of(msg)
