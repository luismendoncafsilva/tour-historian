"""Hybrid retrieval + narration (tools/rag.py) with a fake index, so neither
Chroma nor the local models are needed.
"""

import pytest
from fakes import install_fake_anthropic

from tour_historian.corpus import Chunk
from tour_historian.tools import rag

CHUNKS = [
    Chunk("e1989M", "1989 Tour: won by Greg LeMond. Winning margin 8 seconds "
                    "[e1989M.margin_seconds].", "edition", ["r1"], 1989, "M"),
    Chunk("e1990M", "1990 Tour: won by Greg LeMond.", "edition", ["r2"], 1990, "M"),
    Chunk("s:s1", "1989 stage 1: won by Acacio da Silva.", "stage", ["s1"], 1989, "M"),
]


class _Embedder:
    def encode(self, texts):
        class _Vec(list):
            def tolist(self):
                return list(self)
        return [_Vec([0.1, 0.2])]


class _Collection:
    def __init__(self, ids):
        self._ids = ids
        self.last_n_results = None

    def query(self, query_embeddings, n_results):
        self.last_n_results = n_results
        return {"ids": [self._ids[:n_results]]}


class _BM25:
    def __init__(self, scores):
        self._scores = scores

    def get_scores(self, tokens):
        assert tokens, "query must be tokenized"
        return self._scores


class _Reranker:
    def __init__(self, scores):
        self._scores = scores

    def predict(self, pairs):
        return [self._scores.get(text, 0.0) for _, text in pairs]


@pytest.fixture
def fake_index(monkeypatch):
    def _install(dense_ids, sparse_scores, rerank_scores):
        idx = rag._Index(
            collection=_Collection(dense_ids),
            embedder=_Embedder(),
            reranker=_Reranker(rerank_scores),
            bm25=_BM25(sparse_scores),
            chunks=CHUNKS,
            by_id={c.id: c for c in CHUNKS},
        )
        monkeypatch.setattr(rag, "_load", lambda: idx)
        return idx
    return _install


def test_retrieve_returns_top_k_in_reranker_order(fake_index):
    fake_index(["e1990M", "e1989M", "s:s1"], [0.0, 0.0, 9.0],
               {CHUNKS[0].text: 5.0, CHUNKS[1].text: 1.0, CHUNKS[2].text: 3.0})
    out = rag.retrieve("story of the 1989 Tour", k=2)
    assert [c.id for c in out] == ["e1989M", "s:s1"]


def test_retrieve_pool_is_k_times_candidate_multiplier(fake_index):
    idx = fake_index(["e1989M"], [1.0, 0.0, 0.0], {CHUNKS[0].text: 1.0})
    rag.retrieve("1989", k=2)
    assert idx.collection.last_n_results == 2 * 3


def test_retrieve_defaults_k_from_config(fake_index):
    fake_index(["e1989M", "e1990M", "s:s1"], [1.0, 1.0, 1.0],
               {c.text: 1.0 for c in CHUNKS})
    assert len(rag.retrieve("1989")) == len(CHUNKS)  # top_k (10) > corpus size


def test_load_wires_collection_embedder_reranker_and_bm25(monkeypatch, tmp_path):
    import pickle
    import sys
    from types import ModuleType

    from tour_historian.config import load_config

    chroma_dir = tmp_path / "chroma"
    chroma_dir.mkdir()
    with (chroma_dir / "bm25.pkl").open("wb") as f:
        pickle.dump({"bm25": "bm25-obj", "chunks": CHUNKS}, f)

    class _Client:
        def __init__(self, path):
            assert path == str(chroma_dir)

        def get_collection(self, name):
            assert name == "tour"
            return "collection-obj"

    chromadb = ModuleType("chromadb")
    chromadb.PersistentClient = _Client
    st = ModuleType("sentence_transformers")
    st.SentenceTransformer = lambda model: f"embedder:{model}"
    st.CrossEncoder = lambda model: f"reranker:{model}"
    monkeypatch.setitem(sys.modules, "chromadb", chromadb)
    monkeypatch.setitem(sys.modules, "sentence_transformers", st)

    cfg = load_config().model_copy(update={"chroma_path": str(chroma_dir)})
    monkeypatch.setattr(rag, "load_config", lambda: cfg)
    rag._load.cache_clear()
    try:
        idx = rag._load()
        assert idx.collection == "collection-obj"
        assert idx.embedder == f"embedder:{cfg.models.embedding}"
        assert idx.reranker == f"reranker:{cfg.models.reranker}"
        assert idx.bm25 == "bm25-obj"
        assert set(idx.by_id) == {c.id for c in CHUNKS}
        assert rag._load() is idx        # cached: models load once per process
    finally:
        rag._load.cache_clear()


def test_narrate_sends_chunks_as_context(monkeypatch):
    calls = install_fake_anthropic(
        monkeypatch, ["The 1989 margin was 8 seconds [e1989M.margin_seconds]."])
    text = rag.narrate("story of 1989?", CHUNKS[:1])
    assert text == "The 1989 margin was 8 seconds [e1989M.margin_seconds]."
    content = calls[0]["messages"][0]["content"]
    assert content.startswith("Question: story of 1989?")
    assert f"- {CHUNKS[0].text}" in content
    assert "never drop the" in calls[0]["system"]
