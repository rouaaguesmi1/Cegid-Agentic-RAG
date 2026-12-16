"""
Executor: the entry point for every question.

resolve mode → cache → condense question → run mode → save turns → metrics → cache
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Optional

import config
from core import events
from core.generate import generator
from core.generate.generator import condense_question
from core.memory.conversation import add_turn, get_history
from engine.context import RequestContext, detect_language
from engine.modes.selector import select_mode
from engine.router import route
from infra import vector_store
from infra.cache import query_cache
from observability.logger import log_query, log_response, new_request_id
from observability.metrics import log_rag_metrics

_logger = logging.getLogger(__name__)

OUTPUT_MODES = frozenset({"answer", "summary", "report"})


def execute(
    *,
    query: str,
    mode: str = "auto",
    session_id: str,
    user_id: str,
    metadata_filter: Optional[dict] = None,
    use_cache: bool = True,
    output_mode: str = "answer",
) -> dict:
    """
    Answer a question.

    metadata_filter limits which documents may be searched: {"source": name} or
    {"source": {"$in": [...]}}. The caller is responsible for access control on
    both the session and the filter. Failures return a dict with an "error" key.
    """
    if output_mode not in OUTPUT_MODES:
        raise ValueError(f"Unknown output mode: {output_mode!r}")

    request_id = new_request_id()
    t0 = time.perf_counter()
    resolved = select_mode(query, mode, output_mode)
    language = detect_language(query)
    history = get_history(session_id)
    turn = dict(session_id=session_id, user_id=user_id, request_id=request_id, language=language)
    events.emit("meta", request_id=request_id, mode=resolved)

    # Summaries and reports are always regenerated: each is stored as a new version.
    use_cache = use_cache and output_mode == "answer"
    cache_key = _cache_key(
        query, user_id, resolved, output_mode, language, metadata_filter, history)
    if use_cache:
        cached = query_cache.get(cache_key)
        if cached is not None:
            latency = (time.perf_counter() - t0) * 1000
            cached.update(cached=True, request_id=request_id, latency_ms=latency,
                          retrieval_latency_ms=0.0, generation_latency_ms=0.0)
            _save_turns(query, cached, turn)
            _record_cache_hit(resolved)
            return cached

    log_query(request_id=request_id, query=query, mode=resolved,
              language=language, session_id=session_id)
    try:
        ctx = RequestContext(
            query=query, search_query=query, language=language, history=history,
            metadata_filter=metadata_filter, output_mode=output_mode)
        with ctx.timed("generation"):
            ctx.search_query = condense_question(query, history)
        result = route(ctx, resolved)
    except Exception as e:
        _logger.error("Executor error [%s]: %s", request_id, e, exc_info=True)
        return {"error": str(e), "request_id": request_id, "mode": resolved, "cached": False}

    latency = (time.perf_counter() - t0) * 1000
    context_chunks = result.pop("_context_chunks", [])
    model = result.pop("_model", None) or _chat_model()
    result.update(request_id=request_id, cached=False, latency_ms=latency)
    if mode == "cegid" and resolved != "cegid":
        result["notice"] = (
            "The Cegid model does not support summaries or reports; classic mode was used."
            if config.FINE_TUNED_CEGID_ENABLED
            else "The Cegid model is disabled; classic mode was used."
        )

    _save_turns(query, result, turn)
    if output_mode != "answer" and not result["not_found"]:
        _save_report(query, result["answer"], output_mode, session_id, user_id)

    log_response(request_id=request_id, latency_ms=latency, retrieved_docs=result["chunks"],
                 mode=resolved, steps=len(result["steps"]))
    try:
        log_rag_metrics(
            request_id=request_id,
            session_id=session_id,
            query=query,
            retrieved_docs=context_chunks,
            final_answer=result["answer"],
            retrieval_latency_ms=result["retrieval_latency_ms"],
            generation_latency_ms=result["generation_latency_ms"],
            mode=resolved,
            model_used=model,
            language=language,
            agent_steps=result["steps"],
            not_found=result["not_found"],
        )
    except Exception as e:
        _logger.warning("Metrics logging failed [%s]: %s", request_id, e)

    if use_cache and not result["not_found"]:
        query_cache.set(cache_key, result)
    return result


def _chat_model() -> str:
    return config.OLLAMA_CHAT_MODEL if config.LLM_PROVIDER == "ollama" else config.OPENAI_CHAT_MODEL


def _cache_key(query, user_id, mode, output_mode, language, metadata_filter, history) -> str:
    """Everything that can change the answer, or who may see it, is in the key."""
    def canonical(value):
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return sorted(value)
        return value

    if mode == "cegid":
        model = f"cegid:{config.FINE_TUNED_CEGID_MODEL_PATH}"
    else:
        model = _chat_model()
    fingerprint = hashlib.sha256(
        json.dumps([[t["role"], t["content"]] for t in history]).encode()).hexdigest()
    return json.dumps(
        [user_id, mode, output_mode, language, model, canonical(metadata_filter), fingerprint,
         _index_version(), _prompt_version(), query],
        sort_keys=True, ensure_ascii=False)


@functools.cache
def _prompt_version() -> str:
    """Changes when a prompt file changes, so answers written under old prompts are not reused."""
    digest = hashlib.sha256()
    for path in sorted(generator.PROMPTS_DIR.glob("*.txt")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


def _index_version() -> str:
    """
    Which index answered: switching COLLECTION_NAME, uploading or deleting a
    document changes it, so answers cached from older contents are not reused.
    """
    try:
        return f"{config.COLLECTION_NAME}:{vector_store.collection_stats()['total_chunks']}"
    except Exception:
        return f"{config.COLLECTION_NAME}:unknown"


def _save_turns(query: str, result: dict, turn: dict) -> None:
    """Save the question and answer, for cached answers too."""
    add_turn(role="user", content=query, mode=result["mode"], **turn)
    add_turn(
        role="assistant", content=result["answer"], mode=result["mode"],
        latency_ms=result["latency_ms"],
        retrieval_latency_ms=result["retrieval_latency_ms"],
        generation_latency_ms=result["generation_latency_ms"],
        cached=result["cached"], sources=result.get("chunks") or None, **turn)


def _save_report(query: str, content: str, kind: str, session_id: str, user_id: str) -> None:
    """Store a summary or report, versioned per chat. Failure does not lose the answer."""
    from infra.db import db
    try:
        with db._get_connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM reports WHERE chat_id = ? AND type = ?",
                (session_id, kind),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO reports (id, user_id, chat_id, type, title, content, version, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), user_id, session_id, kind, f"{kind.capitalize()} - {query[:40]}",
                 content, row["v"] + 1, datetime.now(UTC).isoformat()),
            )
            conn.commit()
    except Exception as e:
        _logger.error("Failed to save %s: %s", kind, e, exc_info=True)


def _record_cache_hit(mode: str) -> None:
    try:
        from observability.prometheus import record_cache_hit
        record_cache_hit(mode)
    except Exception as e:
        _logger.warning("Failed to record cache hit: %s", e)
