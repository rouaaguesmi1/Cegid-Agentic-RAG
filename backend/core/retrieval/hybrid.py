"""
Hybrid retrieval: dense + BM25 fused with Reciprocal Rank Fusion, then reranked.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

import config
from core.rerank.cross_encoder import rerank
from core.retrieval.bm25 import bm25_search
from core.retrieval.dense import dense_retrieve
from core.retrieval.scoring import doc_key, relevance_score

_logger = logging.getLogger(__name__)


def reciprocal_rank_fusion(lists: list[list[dict]], k: int = config.RRF_K) -> list[dict]:
    """Fuse ranked lists. Returns new dicts; the inputs are left untouched."""
    fused: dict[tuple, dict] = {}
    for ranked in lists:
        for rank, doc in enumerate(ranked, start=1):
            entry = fused.setdefault(doc_key(doc), {**doc, "rrf_score": 0.0})
            entry["rrf_score"] += 1.0 / (k + rank)
    return sorted(fused.values(), key=lambda d: d["rrf_score"], reverse=True)


def _same_text_key(doc: dict) -> str:
    return re.sub(r"\s+", " ", doc["text"]).strip().casefold()


def collapse_duplicates(ranked: list[dict]) -> list[dict]:
    """
    Keep the best-ranked copy of text that occurs in several places (the same
    PDF uploaded twice, a paragraph repeated on many pages), so copies do not
    take the places of other passages. Where else it occurs goes in `also_in`.
    """
    kept: dict[str, dict] = {}
    for doc in ranked:
        key = _same_text_key(doc)
        if key not in kept:
            kept[key] = {**doc, "also_in": []}
            continue
        meta = doc.get("metadata") or {}
        kept[key]["also_in"].append({"source": meta.get("source", ""), "page": meta.get("page", "")})
    return list(kept.values())


def hybrid_retrieve(
    query: str,
    top_k: int = config.TOP_K_FINAL,
    metadata_filter: Optional[dict] = None,
    do_rerank: bool = True,
) -> list[dict]:
    """
    Return the top_k most relevant chunks, best first.
    Each chunk's `score` is normalized to [0, 1].
    """
    if any(isinstance(c, dict) and "$in" in c and not c["$in"]
           for c in (metadata_filter or {}).values()):
        return []    # nothing is accessible; Chroma rejects an empty $in

    dense_error: Optional[Exception] = None
    try:
        dense_hits = dense_retrieve(
            query, top_k=max(config.TOP_K_DENSE, top_k * 2), metadata_filter=metadata_filter)
    except Exception as e:
        # Keyword search still works when the embedding provider is down.
        _logger.warning("Dense retrieval failed, using BM25 only: %s", e)
        dense_hits, dense_error = [], e

    bm25_hits = bm25_search(
        query, top_k=max(config.TOP_K_BM25, top_k * 2), metadata_filter=metadata_filter)
    if dense_error and not bm25_hits:
        raise dense_error    # an outage must not look like "nothing found"

    fused = collapse_duplicates(reciprocal_rank_fusion([dense_hits, bm25_hits]))
    if do_rerank:
        ranked = rerank(query, fused[: top_k * 4], top_k=top_k)
    else:
        ranked = fused[:top_k]
    return [{**d, "score": relevance_score(d)} for d in ranked]
