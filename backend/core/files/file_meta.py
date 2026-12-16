"""
File metadata persistence: tracks uploaded PDFs, their ingestion state and owner.

Ownership: `user_id` is the owner. A record with no `user_id` is a shared
document: everyone can read it, only admins can delete or replace it.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime

import config
from core.files.json_store import load_list, save_list
from core.files.paths import name_key

_LOCK = threading.Lock()


def _load() -> list[dict]:
    with _LOCK:
        return load_list(config.FILES_META)


def upsert(filename: str, size_bytes: int, chunks: int = 0,
           tables: int = 0, pages: int = 0, state: str = "ready",
           user_id: str | None = None) -> dict:
    """Create or refresh a record. Never changes the owner of an existing record."""
    now = datetime.now(UTC).isoformat()
    with _LOCK:
        files  = load_list(config.FILES_META)
        record = next((f for f in files if f["filename"] == filename), None)
        if record is None:
            record = {"filename": filename, "user_id": user_id, "ingested_at": now}
            files.append(record)
        record.update({
            "size_bytes": size_bytes, "chunks": chunks, "tables": tables,
            "pages": pages, "state": state, "updated_at": now,
        })
        save_list(config.FILES_META, files)
        return record


def can_read(record: dict, user_id: str) -> bool:
    return not record.get("user_id") or record["user_id"] == user_id


def get_all(user_id: str | None = None) -> list[dict]:
    """All records, or only those `user_id` can read."""
    files = _load()
    return files if not user_id else [f for f in files if can_read(f, user_id)]


def remove(filename: str) -> bool:
    with _LOCK:
        files = load_list(config.FILES_META)
        kept  = [f for f in files if f["filename"] != filename]
        if len(kept) == len(files):
            return False
        save_list(config.FILES_META, kept)
        return True


def get_file(filename: str) -> dict | None:
    return next((f for f in _load() if f["filename"] == filename), None)


def find_collision(filename: str) -> dict | None:
    """Find a record that would share a disk file with `filename`, ignoring case."""
    key = name_key(filename)
    return next((f for f in _load() if name_key(f["filename"]) == key), None)
