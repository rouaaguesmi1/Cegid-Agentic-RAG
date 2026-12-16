"""
Ingestion Lifecycle State Machine
===================================
States: idle → uploading → processing → indexed → ready | error

Tracks per-file ingestion state with progress reporting.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Optional

import config

_LOCK  = threading.Lock()
_STATE: dict[str, dict] = {}   # filename → state record

VALID_STATES = {"idle", "uploading", "processing", "indexed", "ready", "error"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def init_file(filename: str, size_bytes: int = 0) -> dict:
    with _LOCK:
        _STATE[filename] = {
            "filename":     filename,
            "state":        "idle",
            "progress":     0,
            "size_bytes":   size_bytes,
            "ingested_at":  None,
            "error":        None,
            "chunks_stored": 0,
            "tables":       0,
            "pages":        0,
            "embedding_status": "pending",
        }
        return _STATE[filename].copy()


def set_state(filename: str, state: str, progress: int = None,
              error: str = None, **kwargs) -> dict:
    assert state in VALID_STATES, f"Invalid state: {state}"
    with _LOCK:
        if filename not in _STATE:
            _STATE[filename] = {"filename": filename}
        rec = _STATE[filename]
        rec["state"] = state
        if progress is not None:
            rec["progress"] = min(100, max(0, progress))
        rec["error"] = error
        for k, v in kwargs.items():
            rec[k] = v
        if state in ("ready", "indexed"):
            rec["ingested_at"] = _now()
            rec["embedding_status"] = "complete"
        return rec.copy()


def get_state(filename: str) -> Optional[dict]:
    with _LOCK:
        return _STATE.get(filename, {}).copy()


def all_states() -> list[dict]:
    with _LOCK:
        return [rec.copy() for rec in _STATE.values()]


def is_ready(filename: str) -> bool:
    s = get_state(filename)
    return s.get("state") in ("ready", "indexed")


def already_indexed(filename: str, collection_name: str = config.COLLECTION_NAME) -> bool:
    """Check if this file is already in the vector store."""
    from infra.vector_store import get_collection
    return bool(get_collection(collection_name).get(where={"source": filename}, limit=1)["ids"])


def remove_file(filename: str):
    with _LOCK:
        _STATE.pop(filename, None)
