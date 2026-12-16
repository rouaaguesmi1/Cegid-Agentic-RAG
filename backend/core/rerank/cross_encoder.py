"""
Cross-encoder reranking. Falls back to the fusion order if the model is missing.

The model (config.RERANKER_MODEL) is downloaded from Hugging Face on first use
when it is not in the local cache.
"""
from __future__ import annotations

import logging
import threading
import time

import config

_logger = logging.getLogger(__name__)

_RETRY_AFTER_S = 600.0       # do not retry a failed load on every query
_lock = threading.Lock()
_reranker = None
_failed_at: float | None = None


def _load_reranker(wait: bool = True):
    """
    Return the model, or None when it cannot be loaded. With wait=False, return
    None at once if another thread is already loading it (startup warm-up), so
    a question is answered with the fusion order instead of waiting a minute.
    """
    if _reranker is not None:
        return _reranker
    if not _lock.acquire(blocking=wait):
        return None
    try:
        return _load_locked()
    finally:
        _lock.release()


def _load_locked():
    global _reranker, _failed_at
    if _reranker is not None:
        return _reranker
    if _failed_at is not None and time.monotonic() - _failed_at < _RETRY_AFTER_S:
        return None
    try:
        from sentence_transformers import CrossEncoder
        from torch.nn import Identity
        _logger.info("Loading reranker %s (downloads on first use)…", config.RERANKER_MODEL)
        # Identity: always get raw logits, whatever the model's default activation.
        _reranker = CrossEncoder(config.RERANKER_MODEL, activation_fn=Identity())
        _failed_at = None
        _logger.info("Reranker ready.")
    except Exception as e:
        _failed_at = time.monotonic()
        _logger.warning(
            "RERANKING DISABLED: could not load %s (%s). Answers will use the "
            "lower-quality fusion order. Retrying in %d minutes.",
            config.RERANKER_MODEL, e, _RETRY_AFTER_S // 60,
        )
    return _reranker


def reranker_status() -> dict:
    """State of the reranker, without loading it (cheap enough for health probes)."""
    if _reranker is not None:
        state = "loaded"
    elif _lock.locked():
        state = "loading"
    else:
        state = "failed" if _failed_at is not None else "not_loaded"
    return {"model": config.RERANKER_MODEL, "state": state}


def rerank(query: str, candidates: list[dict], top_k: int = 5) -> list[dict]:
    """Return the top_k candidates, best first, as new dicts."""
    if not candidates:
        return []
    by_fusion = sorted(candidates, key=lambda d: d.get("rrf_score", d.get("score", 0)), reverse=True)
    model = _load_reranker(wait=False)
    if model is None:
        return by_fusion[:top_k]
    try:
        logits = model.predict([(query, c["text"]) for c in candidates])
    except Exception as e:
        _logger.warning("Reranking failed, using the fusion order: %s", e)
        return by_fusion[:top_k]
    scored = [{**c, "rerank_score": float(s)} for c, s in zip(candidates, logits, strict=True)]
    scored.sort(key=lambda d: d["rerank_score"], reverse=True)
    return scored[:top_k]
