import pytest

import core.explainability.shap_lime as xai
import core.rerank.cross_encoder as cross_encoder

QUERY = "how to validate a transfer"
DOCUMENT = "The transfer validation process requires matching keys today"


class KeywordModel:
    """Scores a chunk by one word, so the right explanation is known."""
    calls = 0

    def predict(self, pairs):
        self.calls += len(pairs)
        return [2.0 if "transfer" in text else -1.0 for _, text in pairs]


@pytest.fixture
def model(monkeypatch):
    fake = KeywordModel()
    monkeypatch.setattr(cross_encoder, "_load_reranker", lambda: fake)
    return fake


@pytest.mark.parametrize("has_lime,method", [(True, "lime"), (False, "leave_one_word_out")])
def test_explanation_reflects_the_model(model, monkeypatch, has_lime, method):
    if has_lime and not xai.HAS_LIME:
        pytest.skip("lime is not installed")
    monkeypatch.setattr(xai, "HAS_LIME", has_lime)
    result = xai.explainability_engine.explain_reranker(QUERY, DOCUMENT)
    assert (result["type"], result["target"], result["method"]) == ("lime", "reranker", method)
    weights = {a["word"]: a["weight"] for a in result["attributions"]}
    assert weights["transfer"] > 1
    assert all(abs(w) < 0.5 for word, w in weights.items() if word != "transfer")
    assert model.calls <= xai.NUM_SAMPLES + 1


def test_no_model_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(cross_encoder, "_load_reranker", lambda: None)
    with pytest.raises(xai.ExplainabilityUnavailable, match="not available"):
        xai.explainability_engine.explain_reranker(QUERY, DOCUMENT)


def test_document_without_words(model):
    assert xai.explainability_engine.explain_reranker(QUERY, " ... ")["attributions"] == []


def test_fake_generation_explanation_is_gone():
    assert not hasattr(xai.explainability_engine, "explain_generation")
