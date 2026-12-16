import copy

import pytest

import core.rerank.cross_encoder as ce
import core.retrieval.bm25 as bm25
import core.retrieval.hybrid as hybrid
from core.language.translator import detect_language
from core.retrieval.filters import matches
from core.retrieval.scoring import relevance_score, serialize_chunks


def doc(text, source="a.pdf", page=1, **extra):
    return {"text": text, "metadata": {"source": source, "page": page}, **extra}


@pytest.fixture
def corpus(monkeypatch):
    """20 strong matches in private.pdf, one weaker match in mine.pdf."""
    docs = [doc("warehouse warehouse parameter", "private.pdf", i) for i in range(20)]
    docs += [doc("the warehouse is described in this long paragraph about stores", "mine.pdf")]
    docs += [doc(f"unrelated topic number {i}", "other.pdf", i) for i in range(40)]
    monkeypatch.setattr(bm25, "get_all_documents", lambda: docs)
    monkeypatch.setattr(bm25, "_snapshot", None)
    bm25.build_index()
    return docs


@pytest.mark.parametrize("where", [{"source": "mine.pdf"}, {"source": {"$in": ["mine.pdf"]}}])
def test_bm25_filters_before_taking_top_k(corpus, where):
    assert [h["metadata"]["source"] for h in bm25.bm25_search("warehouse", 10, where)] == ["mine.pdf"]


def test_bm25_ignores_accents(monkeypatch):
    docs = [doc("Paramètres généraux")] + [doc(f"autre texte {i}") for i in range(5)]
    monkeypatch.setattr(bm25, "get_all_documents", lambda: docs)
    monkeypatch.setattr(bm25, "_snapshot", None)
    bm25.build_index()
    assert bm25.bm25_search("parametres generaux", 1)[0]["text"] == "Paramètres généraux"


def test_unknown_filter_operator_is_rejected():
    with pytest.raises(ValueError):
        matches({"source": "a"}, {"source": {"$ne": "b"}})


def test_rerank_scores_are_monotonic():
    raw = [-1000, -8, -0.5, 0.0, 0.1, 0.9, 1.1, 7, 1000]
    scores = [relevance_score(doc("x", rerank_score=r)) for r in raw]
    assert scores == sorted(scores)
    assert len({round(s, 6) for s in scores[1:-1]}) == len(scores) - 2
    assert all(0 <= s <= 1 for s in scores)


def test_rrf_keeps_chunks_that_share_a_prefix_and_does_not_mutate_inputs():
    header = "| Parameter | Description |" * 20
    ranked = [doc(header + "A"), doc(header + "B"), doc(header + "A", page=2)]
    before = copy.deepcopy(ranked)
    fused = hybrid.reciprocal_rank_fusion([ranked, [ranked[0]]])
    assert len(fused) == 3
    assert fused[0]["text"].endswith("A") and fused[0]["metadata"]["page"] == 1
    assert ranked == before


def test_serializer_previews_and_deduplicates():
    out = serialize_chunks([doc("x" * 400, score=0.5), doc("x" * 400, score=0.5)])
    assert len(out) == 1
    assert out[0]["source"] == "a.pdf" and len(out[0]["text"]) == 301


def test_hybrid_reranks_and_normalizes(monkeypatch):
    class Model:
        def predict(self, pairs):
            return [5.0 if "good" in text else -5.0 for _, text in pairs]
    monkeypatch.setattr(ce, "_reranker", Model())
    monkeypatch.setattr(hybrid, "dense_retrieve",
                        lambda q, **k: [doc("bad", score=0.9), doc("good", score=0.1)])
    monkeypatch.setattr(hybrid, "bm25_search", lambda q, **k: [])
    hits = hybrid.hybrid_retrieve("q", top_k=2)
    assert [h["text"] for h in hits] == ["good", "bad"]
    assert hits[0]["score"] > 0.99 and hits[1]["score"] < 0.01


def test_embedding_outage_uses_bm25_but_is_not_reported_as_nothing_found(monkeypatch):
    def down(q, **k):
        raise RuntimeError("embeddings down")
    monkeypatch.setattr(hybrid, "dense_retrieve", down)
    monkeypatch.setattr(hybrid, "bm25_search", lambda q, **k: [doc("hit", score=2.0, retrieval="bm25")])
    assert len(hybrid.hybrid_retrieve("q", do_rerank=False)) == 1
    monkeypatch.setattr(hybrid, "bm25_search", lambda q, **k: [])
    with pytest.raises(RuntimeError):
        hybrid.hybrid_retrieve("q", do_rerank=False)


def test_no_accessible_documents_returns_nothing_without_searching(monkeypatch):
    monkeypatch.setattr(hybrid, "dense_retrieve", lambda *a, **k: pytest.fail("searched"))
    assert hybrid.hybrid_retrieve("q", metadata_filter={"source": {"$in": []}}) == []


@pytest.mark.parametrize("text,expected", [
    ("Comment configurer le POS ?", "fr"),
    ("Configurer l'entrepôt", "fr"),
    ("Paramètres généraux", "fr"),
    ("How do I configure the POS?", "en"),
    ("Cegid Retail Y2", "en"),
    ("add a comment on the ticket", "en"),
    ("", "en"),
])
def test_detect_language(text, expected):
    assert detect_language(text) == expected


def test_reranking_does_not_wait_for_a_model_that_is_still_loading(monkeypatch):
    monkeypatch.setattr(ce, "_reranker", None)
    monkeypatch.setattr(ce, "_failed_at", None)
    docs = [doc("low", rrf_score=0.1), doc("high", rrf_score=0.9)]
    assert ce._lock.acquire()                 # the startup warm-up is loading it
    try:
        assert ce.reranker_status()["state"] == "loading"
        assert [d["text"] for d in ce.rerank("q", docs, top_k=2)] == ["high", "low"]
    finally:
        ce._lock.release()
    assert ce.reranker_status()["state"] == "not_loaded"
