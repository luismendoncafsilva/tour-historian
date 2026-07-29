"""Index build (index.py) with Chroma and the embedder faked, so the dedup,
batching and BM25 pickling logic is covered without models or network.
"""

import contextlib
import pickle
import sys
from types import ModuleType

import duckdb
import pytest

from tour_historian import index
from tour_historian.config import load_config
from tour_historian.corpus import Chunk

CHUNKS = [
    Chunk("e1989M", "1989 Tour: won by Greg LeMond.", "edition", ["r1", "r2"], 1989, "M"),
    Chunk("c:M:LEMOND", "Greg LeMond (men): 3 editions.", "career", [], None, "M"),
    Chunk("e1989M", "duplicate id", "edition", ["r3"], 1989, "M"),
]


class _FakeCollection:
    def __init__(self):
        self.batches = []

    def add(self, ids, embeddings, documents, metadatas):
        self.batches.append({"ids": ids, "embeddings": embeddings,
                             "documents": documents, "metadatas": metadatas})


class _FakeClient:
    last = None

    def __init__(self, path):
        self.path = path
        self.deleted = []
        self.collection = _FakeCollection()
        _FakeClient.last = self

    def delete_collection(self, name):
        self.deleted.append(name)
        raise RuntimeError("collection absent")   # first-run path

    def create_collection(self, name, metadata=None):
        self.created = (name, metadata)
        return self.collection


class _FakeEmbedder:
    def __init__(self, model):
        self.model = model

    def encode(self, texts, batch_size=32, show_progress_bar=False):
        class _Vec(list):
            def tolist(self):
                return list(self)
        return [_Vec([float(len(t)), 0.0]) for t in texts]


@pytest.fixture
def fake_stack(monkeypatch, tmp_path):
    chromadb = ModuleType("chromadb")
    chromadb.PersistentClient = _FakeClient
    st = ModuleType("sentence_transformers")
    st.SentenceTransformer = _FakeEmbedder
    st.CrossEncoder = object
    monkeypatch.setitem(sys.modules, "chromadb", chromadb)
    monkeypatch.setitem(sys.modules, "sentence_transformers", st)

    cfg = load_config().model_copy(update={"chroma_path": str(tmp_path / "chroma")})
    monkeypatch.setattr(index, "load_config", lambda: cfg)

    @contextlib.contextmanager
    def _conn():
        conn = duckdb.connect(":memory:")
        try:
            yield conn
        finally:
            conn.close()

    monkeypatch.setattr(index, "query_conn", _conn)
    monkeypatch.setattr(index, "build_corpus", lambda conn: list(CHUNKS))
    return tmp_path / "chroma"


def test_build_index_dedupes_ids_and_persists_bm25(fake_stack, capsys):
    n = index.build_index()
    assert n == 2                                   # duplicate chunk id dropped
    assert "duplicate chunk id skipped: e1989M" in capsys.readouterr().out

    batch = _FakeClient.last.collection.batches[0]
    assert batch["ids"] == ["e1989M", "c:M:LEMOND"]
    assert batch["documents"] == [CHUNKS[0].text, CHUNKS[1].text]
    assert batch["metadatas"][0] == {"chunk_type": "edition", "year": 1989,
                                     "gender": "M", "row_ids": "r1,r2"}
    assert batch["metadatas"][1]["year"] == 0       # career chunks have no year
    assert _FakeClient.last.deleted == ["tour"]
    assert _FakeClient.last.created == ("tour", {"hnsw:space": "cosine"})

    with (fake_stack / "bm25.pkl").open("rb") as f:
        blob = pickle.load(f)
    assert [c.id for c in blob["chunks"]] == ["e1989M", "c:M:LEMOND"]
    assert blob["bm25"].get_scores(index.tokenize("LeMond")).size == 2


def test_build_index_batches_large_corpora(monkeypatch, fake_stack):
    many = [Chunk(f"s:{i}", f"stage {i}", "stage", [f"r{i}"], 2000, "M")
            for i in range(2500)]
    monkeypatch.setattr(index, "build_corpus", lambda conn: many)
    assert index.build_index() == 2500
    sizes = [len(b["ids"]) for b in _FakeClient.last.collection.batches]
    assert sizes == [1000, 1000, 500]
