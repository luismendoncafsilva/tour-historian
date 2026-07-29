"""Build the retrieval indexes from the deterministic corpus.

Dense vectors -> Chroma (persistent). Sparse -> BM25 over the same chunks; the chunks
are persisted as JSON (never pickle — the artifact is data, and loading it must not be
able to execute code) and BM25 is re-fitted deterministically at load time.
Run: python -m src.tour_historian.index
"""

from __future__ import annotations

import json
from dataclasses import asdict

from .config import load_config
from .corpus import build_corpus
from .db import query_conn

SPARSE_FILE = "sparse.json"


def build_index() -> int:
    import chromadb
    from sentence_transformers import SentenceTransformer

    cfg = load_config()
    chroma_path = cfg.path("chroma_path")
    chroma_path.mkdir(parents=True, exist_ok=True)

    with query_conn() as conn:
        chunks = build_corpus(conn)

    # Defensive: Chroma's native writer hard-crashes on a duplicate id in a batch.
    # Row_ids are unique after the build fix, but never let a stray dup take down
    # the whole index — drop dup ids and warn.
    seen: set[str] = set()
    deduped = []
    for c in chunks:
        if c.id in seen:
            print(f"  WARN duplicate chunk id skipped: {c.id}", flush=True)
            continue
        seen.add(c.id)
        deduped.append(c)
    chunks = deduped

    embedder = SentenceTransformer(cfg.models.embedding)
    texts = [c.text for c in chunks]
    embeddings = embedder.encode(texts, batch_size=64, show_progress_bar=False)

    client = chromadb.PersistentClient(path=str(chroma_path))
    try:
        client.delete_collection("tour")
    except Exception:  # noqa: BLE001 - first run, collection absent
        pass
    coll = client.create_collection("tour", metadata={"hnsw:space": "cosine"})
    metas = [{"chunk_type": c.chunk_type, "year": c.year or 0,
              "gender": c.gender, "row_ids": ",".join(c.row_ids)} for c in chunks]
    ids = [c.id for c in chunks]
    batch = 1000  # add in batches to keep native HNSW writer memory bounded
    for i in range(0, len(chunks), batch):
        j = i + batch
        coll.add(ids=ids[i:j], embeddings=[e.tolist() for e in embeddings[i:j]],
                 documents=texts[i:j], metadatas=metas[i:j])
        print(f"  added {min(j, len(chunks))}/{len(chunks)}", flush=True)

    (chroma_path / SPARSE_FILE).write_text(
        json.dumps({"chunks": [asdict(c) for c in chunks]}), encoding="utf-8"
    )

    print(f"indexed {len(chunks)} chunks -> {chroma_path}", flush=True)
    return len(chunks)


if __name__ == "__main__":
    build_index()
