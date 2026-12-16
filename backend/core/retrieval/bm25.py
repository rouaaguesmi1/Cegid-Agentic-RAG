"""
BM25 sparse retrieval over the current document corpus.

The index is an immutable (bm25, docs) snapshot swapped in one assignment, so
searches need no lock and never see an index paired with the wrong documents.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from typing import Optional

from rank_bm25 import BM25Okapi

import config
from core.retrieval.filters import matches
from infra.vector_store import get_all_documents

_build_lock = threading.Lock()      # serialises builders: an older build cannot win
_snapshot: Optional[tuple[BM25Okapi, list[dict]]] = None

_STOPWORDS = frozenset(
    "a an and are as at be by do does for from how i in is it of on or that the this to was what "
    "when where which who why will with "
    "au aux avec ce ces comment dans de des du elle en est et il ils je l la le les leur ma mon "
    "nous on ou par pas pour qu que quel quelle qui sa se ses son sont sur un une vous d c s n j"
    .split()
)


def _tokenize(text: str) -> list[str]:
    """Lowercase, accent-insensitive word tokens without EN/FR stop words."""
    folded = unicodedata.normalize("NFKD", text.lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    tokens = re.findall(r"\w+", folded)
    return [t for t in tokens if t not in _STOPWORDS] or tokens


def build_index() -> None:
    global _snapshot
    with _build_lock:
        docs = get_all_documents()
        tokenized = [_tokenize(d["text"]) for d in docs]
        _snapshot = (BM25Okapi(tokenized), docs) if any(tokenized) else None


def bm25_search(
    query: str,
    top_k: int = config.TOP_K_BM25,
    metadata_filter: Optional[dict] = None,
) -> list[dict]:
    snapshot = _snapshot
    if snapshot is None:
        return []
    index, docs = snapshot
    scores = index.get_scores(_tokenize(query))

    # Filter before ranking: otherwise documents the user cannot see use up the top-k.
    allowed = [
        i for i, d in enumerate(docs)
        if scores[i] > 0 and matches(d["metadata"] or {}, metadata_filter)
    ]
    allowed.sort(key=lambda i: scores[i], reverse=True)
    return [
        {
            "text":      docs[i]["text"],
            "metadata":  dict(docs[i]["metadata"] or {}),
            "score":     float(scores[i]),
            "retrieval": "bm25",
        }
        for i in allowed[:top_k]
    ]
