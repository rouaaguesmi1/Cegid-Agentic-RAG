"""
RAG metrics & observability.

Two kinds of numbers live here and must not be confused:

* Retrieval metrics (precision, recall, MRR, hit rate) need to know which
  documents are relevant. That is only known for the reviewed questions used by
  `eval/run_eval.py`, so they are never computed for live queries.
* Live metrics describe what can be observed without ground truth: similarity
  scores, lexical grounding, latency, token estimates, "not found" rate and
  user feedback.

Live metrics are stored in the SQLite `rag_metrics` table.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Optional

import config

_logger = logging.getLogger(__name__)

EVAL_DIR = config.DATA_DIR / "eval"

# Rows written before version 2 hold grounding and similarity values computed on
# truncated chunks with an inflated scale. They are not comparable, so they are
# reported as None instead of being averaged with the new values.
METRIC_VERSION = 2

# USD per million tokens (input, output). Unlisted models have no cost estimate.
_PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
}

_NOT_FOUND = re.compile(
    r"could not find (any )?relevant information"
    r"|n['’]ai pas (pu )?trouv(é|er) (d['’]|aucune )informations? pertinente"
    r"|aucune information pertinente",
    re.IGNORECASE,
)


# ══════════════════════════════════════════════════════════════════
# RETRIEVAL METRICS — offline evaluation only (ground truth required)
# ══════════════════════════════════════════════════════════════════

def precision_at_k(relevant_flags: list[bool], k: int) -> float:
    """Fraction of the top-k results that are relevant."""
    return sum(relevant_flags[:k]) / k if k else 0.0


def recall_at_k(relevant_flags: list[bool], total_relevant: int, k: int) -> float:
    """Fraction of all relevant items found in the top-k results."""
    if total_relevant == 0:
        return 0.0
    return sum(relevant_flags[:k]) / total_relevant


def mean_reciprocal_rank(relevant_flags: list[bool]) -> float:
    """1 / rank of the first relevant result, or 0 if there is none."""
    for i, flag in enumerate(relevant_flags, start=1):
        if flag:
            return 1.0 / i
    return 0.0


# ══════════════════════════════════════════════════════════════════
# LIVE METRICS
# ══════════════════════════════════════════════════════════════════

def _content_words(text: str) -> set[str]:
    """Lower-cased words without accents; short words are dropped, numbers kept."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return {w for w in re.findall(r"\w+", plain) if len(w) > 3 or w.isdigit()}


def grounding_score(answer: str, context_chunks: list[dict]) -> float:
    """
    Share of the answer's content words that also occur in the retrieved context.

    This is a lexical proxy, not a hallucination detector: a correct paraphrase
    scores low, a wrong sentence built from context words scores high, and an
    answer written in another language than its sources scores low.
    """
    answer_words = _content_words(answer or "")
    if not answer_words or not context_chunks:
        return 0.0
    context_words = _content_words(" ".join(c.get("text", "") for c in context_chunks))
    return len(answer_words & context_words) / len(answer_words)


def token_estimate(text: str) -> int:
    """Rough token count: ~4 chars/token."""
    return len(text) // 4


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
    """Approximate USD cost, or None when the model's price is unknown."""
    base = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model or "")
    if base not in _PRICES:
        return None
    price_in, price_out = _PRICES[base]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


# A refusal is one short sentence. Longer answers that mention the phrase are
# partial answers ("I could not find X, but the guide says Y...").
_REFUSAL_MAX_CHARS = 200


def is_not_found(answer: str) -> bool:
    """True when the whole answer says the documents do not contain the answer."""
    text = re.sub(r"^[\s>*_\"“«#]+", "", (answer or "").strip())
    return len(text) <= _REFUSAL_MAX_CHARS and bool(_NOT_FOUND.search(text))


def _source_of(doc: dict) -> str:
    return (doc.get("metadata") or {}).get("source") or doc.get("source") or ""


def _score_of(doc: dict) -> float:
    """Scores arrive normalized; clamp so a bad value cannot distort averages."""
    return min(1.0, max(0.0, float(doc.get("score") or 0.0)))


def _ensure_columns(conn) -> None:
    """Add the columns introduced with METRIC_VERSION 2 to existing databases."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(rag_metrics)")}
    for name, ddl in (
        ("metric_version", "INTEGER NOT NULL DEFAULT 1"),
        ("not_found", "INTEGER"),
    ):
        if name not in existing:
            conn.execute(f"ALTER TABLE rag_metrics ADD COLUMN {name} {ddl}")


def log_rag_metrics(
    *,
    request_id: str,
    session_id: str,
    query: str,
    retrieved_docs: list[dict],
    final_answer: str,
    feedback: Optional[str] = None,        # "up" | "down" | None
    retrieval_latency_ms: float,
    generation_latency_ms: float,
    mode: str,
    model_used: str,
    language: str,
    query_vec: Optional[list[float]] = None,  # accepted for compatibility, unused
    agent_steps: Optional[list] = None,
    not_found: Optional[bool] = None,     # the engine's verdict, when it has one
) -> dict:
    """
    Compute and persist the live metrics of one query.

    `retrieved_docs` are the full chunks given to the model, with `score` already
    normalized to [0, 1]. Reporting failures are logged, never raised.
    """
    retrieved_docs = retrieved_docs or []
    final_answer = final_answer or ""
    retrieval_latency_ms = float(retrieval_latency_ms or 0.0)
    generation_latency_ms = float(generation_latency_ms or 0.0)

    scores = [_score_of(d) for d in retrieved_docs]
    if not_found is None:
        not_found = not retrieved_docs or is_not_found(final_answer)
    # Nothing is claimed in a "not found" answer, so there is nothing to ground.
    grounding = None if not_found else grounding_score(final_answer, retrieved_docs)

    tokens_query = token_estimate(query)
    tokens_context = sum(token_estimate(d.get("text", "")) for d in retrieved_docs)
    tokens_answer = token_estimate(final_answer)
    cost = estimate_cost(model_used, tokens_query + tokens_context, tokens_answer)

    record = {
        "ts": datetime.now(UTC).isoformat(),
        "request_id": request_id,
        "session_id": session_id,
        "query": query,
        "mode": mode,
        "model": model_used,
        "language": language,
        "retrieved_docs": len(retrieved_docs),
        "doc_sources": [_source_of(d) for d in retrieved_docs[:5]],
        "scores": [round(s, 4) for s in scores],
        "avg_similarity": round(sum(scores) / len(scores), 4) if scores else 0.0,
        "top_similarity": round(max(scores), 4) if scores else 0.0,
        "grounding": None if grounding is None else round(grounding, 4),
        "not_found": not_found,
        "tokens_query": tokens_query,
        "tokens_context": tokens_context,
        "tokens_answer": tokens_answer,
        "tokens_total": tokens_query + tokens_context + tokens_answer,
        "cost": cost,
        "retrieval_latency_ms": round(retrieval_latency_ms, 1),
        "generation_latency_ms": round(generation_latency_ms, 1),
        "total_latency_ms": round(retrieval_latency_ms + generation_latency_ms, 1),
        "feedback": feedback,
        "agent_steps": agent_steps or [],
        "retrieval_logs": [
            {
                "source": _source_of(d) or "unknown",
                "score": round(_score_of(d), 4),
                "snippet": d.get("text", "")[:150],
            }
            for d in retrieved_docs[:5]
        ],
    }

    try:
        _store(record)
    except Exception as e:
        _logger.warning("Database metrics logging failed [%s]: %s", request_id, e)

    try:
        from observability.prometheus import (
            record_latency_breakdown,
            record_quality_metrics,
            record_query,
            record_token_usage,
        )
        record_query(mode, not_found)
        record_token_usage(model_used, record["tokens_total"])
        record_quality_metrics(
            mode, grounding, record["avg_similarity"] if scores else None
        )
        record_latency_breakdown(
            mode, retrieval_latency_ms / 1000.0, generation_latency_ms / 1000.0
        )
    except Exception as e:
        _logger.warning("Prometheus metrics logging failed: %s", e)

    try:
        from observability.mlflow import log_rag_run_to_mlflow
        log_rag_run_to_mlflow(record)
    except Exception as e:
        _logger.warning("MLflow logging failed: %s", e)

    return record


def _store(record: dict) -> None:
    from infra.db import db

    with db._get_connection() as conn:
        _ensure_columns(conn)
        row = conn.execute(
            "SELECT user_id FROM chats WHERE id = ?", (record["session_id"],)
        ).fetchone()
        if not row:
            _logger.info(
                "Metrics for request %s not stored: unknown chat", record["request_id"]
            )
            return
        values = {
            "id": str(uuid.uuid4()),
            "user_id": row["user_id"],
            **{k: record[k] for k in (
                "session_id", "request_id", "query", "mode", "model", "language",
                "retrieved_docs", "avg_similarity", "top_similarity",
                "tokens_query", "tokens_context", "tokens_answer", "tokens_total",
                "retrieval_latency_ms", "generation_latency_ms", "total_latency_ms",
                "feedback", "ts",
            )},
            "doc_sources": json.dumps(record["doc_sources"], ensure_ascii=False),
            "scores": json.dumps(record["scores"]),
            "agent_steps": json.dumps(record["agent_steps"], ensure_ascii=False),
            "retrieval_logs": json.dumps(record["retrieval_logs"], ensure_ascii=False),
            "cost": record["cost"] or 0.0,
            "hallucination_proxy": record["grounding"] or 0.0,  # legacy column name
            "not_found": int(record["not_found"]),
            "metric_version": METRIC_VERSION,
            # Legacy NOT NULL columns that cannot be measured on live queries.
            "precision_at_k": 0.0,
            "recall_at_k": 0.0,
            "mrr": 0.0,
            "uncertainty": 0.0,
            "context_efficiency": 0.0,
        }
        conn.execute(
            f"INSERT OR REPLACE INTO rag_metrics ({', '.join(values)}) "  # noqa: S608 (fixed column names)
            f"VALUES ({', '.join('?' * len(values))})",
            tuple(values.values()),
        )
        conn.commit()


# ══════════════════════════════════════════════════════════════════
# ANALYTICS READER
# ══════════════════════════════════════════════════════════════════

_LEGACY_FIELDS = (
    "precision_at_k", "recall_at_k", "mrr", "uncertainty", "context_efficiency",
)


def _public_row(row: dict) -> dict:
    """Turn a database row into what the API exposes."""
    current = (row.pop("metric_version", 1) or 1) >= METRIC_VERSION
    for key in _LEGACY_FIELDS:
        row.pop(key, None)

    for key in ("doc_sources", "scores", "agent_steps", "retrieval_logs"):
        try:
            row[key] = json.loads(row[key]) if row.get(key) else []
        except (TypeError, ValueError):
            row[key] = []

    grounding = row.pop("hallucination_proxy", None)
    not_found = row.get("not_found")
    row["not_found"] = None if not_found is None else bool(not_found)
    if current:
        row["grounding"] = None if row["not_found"] else grounding
    else:
        row["grounding"] = None
        row["avg_similarity"] = None
        row["top_similarity"] = None
        row["scores"] = []
        for entry in row["retrieval_logs"]:
            if isinstance(entry, dict):
                entry["score"] = None
    if not row.get("cost"):
        row["cost"] = None   # 0 is stored when the price is unknown
    return row


def read_metrics(limit: int = 100, user_id: str | None = None) -> list[dict]:
    """Most recent metric rows first, optionally for one user."""
    from infra.db import db

    where, params = ("WHERE user_id = ?", [user_id]) if user_id else ("", [])
    limit = max(1, min(int(limit), 1000))
    try:
        with db._get_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM rag_metrics {where} ORDER BY ts DESC LIMIT ?",  # noqa: S608 (constant clause)
                (*params, limit),
            ).fetchall()
    except Exception as e:
        _logger.warning("Metrics read failed: %s", e)
        return []
    return [_public_row(dict(r)) for r in rows]


def _avg(rows: list[dict], key: str) -> Optional[float]:
    """Mean over the rows that have a value, or None if none do."""
    values = [r[key] for r in rows if r.get(key) is not None]
    return round(sum(values) / len(values), 4) if values else None


def latest_evaluation() -> Optional[dict]:
    """Summary of the last offline evaluation, or None if it was never run."""
    path = EVAL_DIR / "latest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: data[k] for k in (
            "run_at", "n_questions", "hit_rate", "precision_at_k", "recall_at_k", "mrr", "k",
        )}
    except FileNotFoundError:
        return None
    except Exception as e:
        _logger.warning("Unreadable evaluation summary %s: %s", path, e)
        return None


def aggregate_metrics(user_id: str | None = None) -> dict:
    """Aggregated stats for the dashboard. Averages are None when nothing was measured."""
    rows = read_metrics(500, user_id=user_id)
    feedback = {"up": 0, "down": 0, "none": 0}
    for r in rows:
        rating = r.get("feedback")
        feedback[rating if rating in ("up", "down") else "none"] += 1
    rated = feedback["up"] + feedback["down"]
    return {
        "total_queries": len(rows),
        "avg_similarity": _avg(rows, "avg_similarity"),
        "avg_top_similarity": _avg(rows, "top_similarity"),
        "avg_grounding": _avg(rows, "grounding"),
        "not_found_rate": _avg(rows, "not_found"),
        "avg_retrieval_ms": _avg(rows, "retrieval_latency_ms"),
        "avg_generation_ms": _avg(rows, "generation_latency_ms"),
        "avg_total_ms": _avg(rows, "total_latency_ms"),
        "avg_tokens_total": _avg(rows, "tokens_total"),
        "feedback": feedback,
        "feedback_ratio": round(feedback["up"] / rated, 3) if rated else None,
        "evaluation": latest_evaluation(),
    }


def get_sessions_history(user_id: str | None = None) -> list[dict]:
    """Metrics grouped by session, most recent session first."""
    sessions: dict[str, list[dict]] = {}
    for row in read_metrics(1000, user_id=user_id):      # newest first
        sessions.setdefault(row.get("session_id") or "unknown", []).append(row)
    return [
        {
            "session_id": sid,
            "created_at": rows[-1].get("ts"),
            "queries": rows,
            "total_queries": len(rows),
            "avg_latency_ms": _avg(rows, "total_latency_ms") or 0.0,
            "avg_grounding": _avg(rows, "grounding"),
        }
        for sid, rows in sessions.items()
    ]
