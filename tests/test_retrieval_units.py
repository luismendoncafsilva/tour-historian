"""Pure retrieval helpers: BM25 tokenization (index.py) and RRF fusion (tools/rag.py).

Imported directly so neither chromadb nor sentence-transformers is required.
"""

from tour_historian.index import _tokenize
from tour_historian.tools.rag import _rrf


def test_tokenize_lowercases_and_drops_punctuation():
    assert _tokenize("1989 Tour: LeMond's 8-second margin!") == [
        "1989", "tour", "lemond", "s", "8", "second", "margin"]


def test_tokenize_empty():
    assert _tokenize("—  ") == []


def test_rrf_rewards_agreement_between_both_rankers():
    fused = _rrf(["a", "b", "c"], ["c", "b", "z"], rrf_k=60)
    assert set(fused) == {"a", "b", "c", "z"}
    # b and c appear in both lists, a and z in only one.
    assert set(fused[:2]) == {"b", "c"}
    assert fused[-1] == "z"


def test_rrf_keeps_dense_order_when_sparse_is_empty():
    assert _rrf(["a", "b", "c"], [], rrf_k=60) == ["a", "b", "c"]


def test_rrf_small_k_weights_top_ranks_more_strongly():
    # with k=1 the head of each list dominates, so a top-1-only id outranks
    # an id that is second in both lists.
    assert _rrf(["a", "x"], ["b", "x"], rrf_k=1)[0] in {"a", "b"}


def test_rrf_empty_inputs():
    assert _rrf([], [], rrf_k=60) == []
