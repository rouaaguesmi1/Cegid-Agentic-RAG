"""
Explains why the reranker scored a chunk the way it did for a given query.

The explanation is computed on the real cross-encoder: words are removed from the
chunk and the change in score is measured. There is deliberately no explanation of
the generated answer: the LLM is a remote API whose internals are not observable.
"""
from __future__ import annotations

import re
from typing import Any

try:
    from lime.lime_text import LimeTextExplainer
    HAS_LIME = True
except ImportError:
    HAS_LIME = False

MAX_DOCUMENT_CHARS = 2000   # the cross-encoder truncates long inputs anyway
NUM_SAMPLES = 200           # each sample is one cross-encoder forward pass
NUM_FEATURES = 20


class ExplainabilityUnavailable(RuntimeError):
    """No reranker model is loaded, so there is nothing to explain."""


class ExplainabilityEngine:
    def explain_reranker(self, query: str, document: str) -> dict[str, Any]:
        """
        Word contributions to the reranker score of `document` for `query`.

        Weights are in reranker score units: positive words raise the relevance
        score, negative words lower it.
        """
        from core.rerank.cross_encoder import _load_reranker

        model = _load_reranker()
        if model is None:
            raise ExplainabilityUnavailable(
                "The reranker model is not available, so its scores cannot be explained."
            )
        document = document[:MAX_DOCUMENT_CHARS]
        method = "lime" if HAS_LIME else "leave_one_word_out"
        def score(texts: list[str]) -> list[float]:
            return [float(s) for s in model.predict([(query, t) for t in texts])]

        if not re.search(r"\w", document):
            weights = []
        elif HAS_LIME:
            weights = self._lime(score, document)
        else:
            weights = self._leave_one_out(score, document)
        return {
            "type": "lime",
            "target": "reranker",
            "method": method,
            "attributions": [{"word": w, "weight": round(float(v), 6)} for w, v in weights],
        }

    @staticmethod
    def _lime(score, document: str) -> list[tuple[str, float]]:
        import numpy as np

        def classifier(texts):
            raw = np.array(score(list(texts)))
            return np.column_stack([-raw, raw])

        explainer = LimeTextExplainer(class_names=["irrelevant", "relevant"], random_state=0)
        explanation = explainer.explain_instance(
            document, classifier, num_features=NUM_FEATURES, num_samples=NUM_SAMPLES
        )
        return explanation.as_list()

    @staticmethod
    def _leave_one_out(score, document: str) -> list[tuple[str, float]]:
        words = list(dict.fromkeys(re.findall(r"\w+", document)))[:NUM_SAMPLES]
        variants = [re.sub(rf"\b{re.escape(w)}\b", "", document) for w in words]
        base, *others = score([document, *variants])
        weights = [(w, base - s) for w, s in zip(words, others, strict=True)]
        return sorted(weights, key=lambda x: abs(x[1]), reverse=True)[:NUM_FEATURES]


explainability_engine = ExplainabilityEngine()
