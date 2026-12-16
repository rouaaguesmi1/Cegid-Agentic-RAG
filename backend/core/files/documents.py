"""
Store, replace and delete documents.

A document lives in four places: the PDF on disk, the vector index, extracted
images and the metadata record. These functions keep them in step, and restore
the previous version when a step fails.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import config
from core.files import file_meta
from core.files.paths import name_key, upload_path
from core.images import image_store
from core.retrieval.bm25 import build_index
from infra.cache import query_cache
from infra.vector_store import delete_by_source, get_collection

_logger = logging.getLogger(__name__)
_BATCH = 500
_busy: set[str] = set()
_busy_lock = threading.Lock()


class DocumentBusy(Exception):
    """Another request is already changing this document."""


class UploadRejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class exclusive:
    """Allow one change at a time per document; a second one fails immediately."""

    def __init__(self, filename: str):
        self._key = name_key(filename)

    def __enter__(self):
        with _busy_lock:
            if self._key in _busy:
                raise DocumentBusy()
            _busy.add(self._key)

    def __exit__(self, *exc):
        with _busy_lock:
            _busy.discard(self._key)


def _staging_path(suffix: str) -> Path:
    staging = config.UPLOAD_DIR / ".incoming"
    staging.mkdir(exist_ok=True)
    return staging / f"{uuid.uuid4().hex}{suffix}"


def receive(stream: BinaryIO) -> tuple[Path, int]:
    """Copy an upload to a staging file, enforcing the size limit and PDF signature."""
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    path, size = _staging_path(".pdf"), 0
    try:
        with open(path, "wb") as out:
            while block := stream.read(1024 * 1024):
                if size == 0 and b"%PDF-" not in block[:1024]:
                    raise UploadRejected(400, "This file is not a PDF.")
                size += len(block)
                if size > limit:
                    raise UploadRejected(413, f"File is larger than {config.MAX_UPLOAD_MB} MB.")
                out.write(block)
        if size == 0:
            raise UploadRejected(400, "The file is empty.")
        return path, size
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def same_content(a: Path, b: Path) -> bool:
    def digest(p: Path) -> str:
        with open(p, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    return a.exists() and b.exists() and digest(a) == digest(b)


def _snapshot(source: str) -> dict:
    return get_collection().get(where={"source": source},
                                include=["documents", "metadatas", "embeddings"])


def _restore(source: str, snap: dict) -> None:
    delete_by_source(source)
    col = get_collection()
    for i in range(0, len(snap["ids"]), _BATCH):
        part = slice(i, i + _BATCH)
        col.upsert(ids=snap["ids"][part], documents=snap["documents"][part],
                   metadatas=snap["metadatas"][part], embeddings=snap["embeddings"][part])
    build_index()


def store(staged: Path, filename: str, size: int, owner: str | None,
          ingest: Callable[..., dict]) -> dict:
    """Index a staged PDF as `filename`, replacing any earlier version."""
    final = upload_path(filename)
    old_index = _snapshot(filename)
    old_images = {m["id"] for m in image_store.get_images_for_source(filename)}
    backup, placed = None, False
    try:
        # Chunk ids depend on content, so the old version's must go first.
        delete_by_source(filename)
        result = ingest(staged, source_name=filename)
        if result["chunks_stored"] <= 0:
            raise UploadRejected(422, "No text could be extracted from this PDF.")
        if final.exists():
            backup = _staging_path(".bak")
            os.replace(final, backup)
        os.replace(staged, final)
        placed = True
        file_meta.upsert(filename, size, result["chunks_stored"], result["tables"],
                         result["pages_processed"], state="ready", user_id=owner)
    except BaseException:
        if backup:
            if backup.exists():
                os.replace(backup, final)
        elif placed:
            final.unlink(missing_ok=True)
        _restore(filename, old_index)
        added = {m["id"] for m in image_store.get_images_for_source(filename)} - old_images
        image_store.delete_images(added)
        raise
    finally:
        staged.unlink(missing_ok=True)
        query_cache.clear()
    image_store.delete_images(old_images)
    if backup:
        backup.unlink(missing_ok=True)
    return result


def delete(filename: str) -> dict:
    """Remove a document everywhere."""
    path, trash = upload_path(filename), None
    if path.exists():
        # Move first: if the file is locked we fail before touching the index.
        trash = _staging_path(".deleted")
        os.replace(path, trash)
    try:
        deleted = delete_by_source(filename)
    except BaseException:
        if trash:
            os.replace(trash, path)
        raise
    file_meta.remove(filename)
    query_cache.clear()
    build_index()
    images = image_store.delete_images_for_source(filename)
    if trash:
        try:
            trash.unlink()
        except OSError:
            _logger.warning("Could not remove %s", trash)
    return {"deleted_chunks": deleted, "images_removed": images}


def indexed_sources() -> dict[str, dict]:
    """Chunk and page counts per indexed source."""
    out: dict[str, dict] = {}
    for meta in get_collection().get(include=["metadatas"])["metadatas"]:
        if source := (meta or {}).get("source"):
            entry = out.setdefault(source, {"chunks": 0, "pages": set()})
            entry["chunks"] += 1
            if meta.get("page") is not None:
                entry["pages"].add(meta["page"])
    return {s: {"chunks": e["chunks"], "pages": len(e["pages"])} for s, e in out.items()}
