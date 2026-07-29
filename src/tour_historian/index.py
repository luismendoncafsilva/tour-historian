"""Build the retrieval indexes from the deterministic corpus.

Dense vectors -> Chroma (persistent). Sparse -> BM25 (pickled) over the same chunks.
Run: python -m src.tour_historian.index
"""

from __future__ import annotations

import logging
import pickle
import re

from .config import load_config
from .corpus import build_corpus
from .db import open_query_conn

logger = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def build_index() -> int:
    import chromadb
    from rank_bm25 import BM25Okapi
    from sentence_transformers import SentenceTransformer

    cfg = load_config()
    chroma_path = cfg.path("chroma_path")
    chroma_path.mkdir(parents=True, exist_ok=True)

    conn = open_query_conn()
    try:
        chunks = build_corpus(conn)
    finally:
        conn.close()
    if not chunks:
        raise ValueError("corpus is empty — is the DuckDB build up to date?")

    # Defensive: Chroma's native writer hard-crashes on a duplicate id in a batch.
    # Row_ids are unique after the build fix, but never let a stray dup take down
    # the whole index — drop dup ids and warn.
    seen: set[str] = set()
    deduped = []
    for c in chunks:
        if c.id in seen:
            logger.warning("duplicate chunk id skipped: %s", c.id)
            continue
        seen.add(c.id)
        deduped.append(c)
    chunks = deduped

    embedder = SentenceTransformer(cfg.models.embedding)
    texts = [c.text for c in chunks]
    embeddings = embedder.encode(texts, batch_size=64, show_progress_bar=False)

    client = chromadb.PersistentClient(path=str(chroma_path))
    # get_or_create makes the reset unconditional, so there is no first-run
    # "collection absent" exception to swallow.
    client.get_or_create_collection("tour")
    client.delete_collection("tour")
    coll = client.create_collection("tour", metadata={"hnsw:space": "cosine"})
    metas = [{"chunk_type": c.chunk_type, "year": c.year or 0,
              "gender": c.gender, "row_ids": ",".join(c.row_ids)} for c in chunks]
    ids = [c.id for c in chunks]
    batch = 1000  # add in batches to keep native HNSW writer memory bounded
    for i in range(0, len(chunks), batch):
        j = i + batch
        coll.add(ids=ids[i:j], embeddings=[e.tolist() for e in embeddings[i:j]],
                 documents=texts[i:j], metadatas=metas[i:j])
        logger.info("added %d/%d", min(j, len(chunks)), len(chunks))

    bm25 = BM25Okapi([_tokenize(t) for t in texts])
    with (chroma_path / "bm25.pkl").open("wb") as f:
        pickle.dump({"bm25": bm25, "chunks": chunks}, f)

    logger.info("indexed %d chunks -> %s", len(chunks), chroma_path)
    return len(chunks)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    build_index()
