"""
Lightweight structured logger for queries, responses, latency, and feedback.
No external services required — writes JSONL to disk.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)

_logger = logging.getLogger("rag_system")


def _append(path: Path, record: dict) -> None:
    record["ts"] = datetime.now(UTC).isoformat()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def log_query(
    *,
    request_id: str,
    query: str,
    mode: str,
    language: str,
    session_id: str,
) -> None:
    record = {
        "type": "query",
        "request_id": request_id,
        "query": query,
        "mode": mode,
        "language": language,
        "session_id": session_id,
    }
    _append(config.LOGS_DIR / "queries.jsonl", record)
    _logger.info("QUERY [%s] mode=%s query=%r", request_id, mode, query[:80])


def log_response(
    *,
    request_id: str,
    latency_ms: float,
    retrieved_docs: list[dict],
    mode: str,
    steps: int = 0,
) -> None:
    record = {
        "type": "response",
        "request_id": request_id,
        "latency_ms": latency_ms,
        "num_docs": len(retrieved_docs),
        "mode": mode,
        "agent_steps": steps,
        "doc_sources": [
            (d.get("metadata") or {}).get("source") or d.get("source", "")
            for d in retrieved_docs[:5]
        ],
    }
    _append(config.LOGS_DIR / "responses.jsonl", record)
    _logger.info(
        "RESPONSE [%s] latency=%.0fms docs=%d",
        request_id, latency_ms, len(retrieved_docs),
    )


def log_feedback(
    *,
    request_id: str,
    query: str,
    response: str,
    rating: str,          # "up" | "down"
    chunks: list[dict],
    session_id: str = "",
    user_id: str | None = None,
) -> None:
    """Store one rating. With `user_id`, only that user's own request is updated."""
    record = {
        "type": "feedback",
        "request_id": request_id,
        "rating": rating,
        "query": query,
        "response_snippet": response[:300],
        "chunks": chunks,
        "session_id": session_id,
    }
    _append(config.FEEDBACK_FILE, record)
    _logger.info("FEEDBACK [%s] rating=%s", request_id, rating)

    # Report to Prometheus
    try:
        from observability.prometheus import record_feedback
        record_feedback(rating)
    except Exception as pe:
        _logger.warning("Prometheus feedback recording failed: %s", pe)

    # Persist feedback to relational SQLite database
    try:
        from infra.db import db
        with db._get_connection() as conn:
            row = conn.execute(
                "SELECT user_id FROM rag_metrics WHERE request_id = ?", (request_id,)
            ).fetchone()
            owner = row["user_id"] if row else None
            if owner is None and session_id:
                # Cached answers have no metrics row; fall back to the chat's owner.
                chat = conn.execute(
                    "SELECT user_id FROM chats WHERE id = ?", (session_id,)
                ).fetchone()
                owner = chat["user_id"] if chat else None
            if user_id and owner and owner != user_id:
                _logger.warning("Feedback on another user's request ignored [%s]", request_id)
                return
            owner = user_id or owner
            if owner is None:
                _logger.warning("Feedback for unknown request not stored [%s]", request_id)
                return

            conn.execute(
                "UPDATE rag_metrics SET feedback = ? WHERE request_id = ?", (rating, request_id)
            )
            # One rating per request: the latest one wins.
            conn.execute(
                "DELETE FROM feedback WHERE request_id = ? AND user_id = ?", (request_id, owner)
            )
            conn.execute(
                """
                INSERT INTO feedback (id, user_id, request_id, query, response, rating, chunks, session_id, ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), owner, request_id, query, response, rating,
                    json.dumps(chunks, ensure_ascii=False), session_id,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
    except Exception as fe:
        _logger.warning("Failed to log feedback to database [%s]: %s", request_id, fe)


def new_request_id() -> str:
    return str(uuid.uuid4())
