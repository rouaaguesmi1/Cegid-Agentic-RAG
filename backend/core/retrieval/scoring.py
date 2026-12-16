"""Relevance scores and chunk serialization, shared by every answer mode."""
from __future__ import annotations

import math

import config

PREVIEW_CHARS = 300


def doc_key(doc: dict) -> tuple:
    """Identity of a chunk: same text on another page or file is a different chunk."""
    meta = doc.get("metadata") or {}
    return (meta.get("source", ""), meta.get("page", ""), doc["text"])


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-min(x, 700.0)))
    e = math.exp(max(x, -700.0))
    return e / (1.0 + e)


def _clip(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def relevance_score(doc: dict) -> float:
    """
    Map a chunk's raw score to [0, 1], monotonically for each score type.

    The type decides the mapping, never the value. Scores of different types
    are not comparable, but all chunks of one result share the same type.
    """
    if doc.get("rerank_score") is not None:
        return sigmoid(float(doc["rerank_score"]))
    if doc.get("rrf_score") is not None:
        best = 2.0 / (config.RRF_K + 1)      # ranked first by both retrievers
        return _clip(doc["rrf_score"] / best)
    score = float(doc.get("score") or 0.0)
    if doc.get("retrieval") == "bm25":       # unbounded, non-negative
        return _clip(score / (1.0 + score)) if score > 0 else 0.0
    return _clip(score)                      # cosine similarity or already normalized


def serialize_chunks(chunks: list[dict]) -> list[dict]:
    """Shape chunks for the API: short preview plus source information."""
    out, seen = [], set()
    for c in chunks:
        key = doc_key(c)
        if key in seen:
            continue
        seen.add(key)
        meta, text = c.get("metadata") or {}, c["text"]
        out.append({
            "text":     text[:PREVIEW_CHARS] + ("…" if len(text) > PREVIEW_CHARS else ""),
            "source":   meta.get("source", ""),
            "page":     meta.get("page", ""),
            "section":  meta.get("section_title", ""),
            "score":    round(relevance_score(c), 4),
            "language": meta.get("language", ""),
        })
    return out
