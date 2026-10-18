"""Lexical retrieval: tokenization and BM25 ranking."""

import pytest

from pmem.retrieval import LexicalIndex, tokenize


def test_tokenize_splits_identifiers_into_their_parts():
    assert tokenize("Service Access (svc_access) v3, released.") == [
        "service", "access", "svc", "access", "v3", "released"]


def test_the_object_the_query_names_ranks_first():
    index = LexicalIndex({
        "a": "runtime access policy svc_access production conclusion passed",
        "b": "settlement worker svc_settle production conclusion withdrawn",
    })
    assert index.search("inspect svc_settle current version", 5)[0] == "b"


def test_rare_terms_outrank_common_ones():
    index = LexicalIndex({
        "common": "service policy version production service policy version production",
        "rare": "service policy version production finance_audit_feed",
    })
    assert index.search("service policy production finance_audit_feed", 1) == ["rare"]


def test_bounded_result_returns_at_most_k_best_first():
    documents = {f"c{number}": f"audit exporter svc_{number} production"
                 for number in range(6)}
    index = LexicalIndex(documents)
    served = index.search("audit exporter svc_3 production", 3)
    assert len(served) == 3
    assert served[0] == "c3"


def test_unmatched_documents_are_omitted_not_padded():
    index = LexicalIndex({"a": "settlement worker", "b": "audit exporter"})
    assert index.search("unrelated_vector", 5) == []
    assert len(index) == 2


def test_ranking_is_stable_across_identical_queries():
    index = LexicalIndex({"a": "shared term", "b": "shared term", "c": "shared term"})
    assert index.search("shared term", 3) == index.search("shared term", 3) == ["a", "b", "c"]


def test_search_rejects_a_nonpositive_k():
    with pytest.raises(ValueError):
        LexicalIndex({"a": "x"}).search("x", 0)


def test_an_empty_index_serves_nothing():
    index = LexicalIndex({})
    assert len(index) == 0
    assert index.search("anything", 3) == []
