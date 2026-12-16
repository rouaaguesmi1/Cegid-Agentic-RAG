"""
ChromaDB vector store abstraction.
Wraps collection creation, upsert, search and per-source maintenance.

One writer per collection: Chroma keeps each collection's vector index in the
memory of every process that uses it, and saves it whole. Two processes writing
the same collection overwrite each other's vectors (reproduced: 4,000 rows
written by two processes, 15 readable afterwards). The first process to write a
collection therefore claims it with an OS file lock, held until it exits, and
any other process trying to write it gets WriterConflict. Writing *different*
collections from different processes is safe.
"""
from __future__ import annotations

import random
import threading
from collections.abc import Iterable
from typing import Any, Optional

import chromadb
from chromadb.config import Settings
from filelock import FileLock, Timeout

import config

_client: Optional[chromadb.ClientAPI] = None
_client_lock  = threading.Lock()
_READ_BATCH   = 5000
_WRITE_BATCH  = 1000
_DELETE_BATCH = 500
_VERIFY_BATCH = 500
_writer_claims: dict[str, FileLock] = {}


class WriterConflict(RuntimeError):
    """Another process is writing this collection."""


def _claim_writer(collection_name: str) -> None:
    """Become the only process allowed to write this collection, until exit."""
    if collection_name in _writer_claims:
        return
    with _client_lock:
        if collection_name in _writer_claims:
            return
        config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(config.CHROMA_DIR / f".writer-{collection_name}.lock"))
        try:
            lock.acquire(timeout=0)
        except Timeout:
            raise WriterConflict(
                f"Another process is writing the '{collection_name}' collection (probably the "
                "running backend). Two writers corrupt the index: upload through the app, or "
                "stop the backend first."
            ) from None
        _writer_claims[collection_name] = lock


def _get_client() -> chromadb.ClientAPI:
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = chromadb.PersistentClient(
                    path=str(config.CHROMA_DIR),
                    settings=Settings(anonymized_telemetry=False),
                )
    return _client


def get_collection(name: str = config.COLLECTION_NAME) -> chromadb.Collection:
    return _get_client().get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def upsert_chunks(
    chunks: list[dict],
    embeddings: list[list[float]],
    collection_name: str = config.COLLECTION_NAME,
) -> int:
    """
    chunks: list of {"id", "text", "metadata"}
    embeddings: parallel list of vectors
    """
    if len(chunks) != len(embeddings):
        raise ValueError(f"{len(chunks)} chunks but {len(embeddings)} embeddings")
    _claim_writer(collection_name)
    col  = get_collection(collection_name)
    step = min(_WRITE_BATCH, _get_client().get_max_batch_size())
    for i in range(0, len(chunks), step):
        part = chunks[i:i + step]
        col.upsert(
            ids=[c["id"] for c in part],
            documents=[c["text"] for c in part],
            embeddings=embeddings[i:i + step],
            metadatas=[c["metadata"] for c in part],
        )
    return len(chunks)


def dense_search(
    query_embedding: list[float],
    top_k: int = config.TOP_K_DENSE,
    where: Optional[dict] = None,
    collection_name: str = config.COLLECTION_NAME,
) -> list[dict]:
    col = get_collection(collection_name)
    kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": min(top_k, col.count() or 1),
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where

    results = col.query(**kwargs)

    hits = []
    for doc_id, doc, meta, dist in zip(
        results["ids"][0],
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
        strict=True,
    ):
        hits.append({
            "id": doc_id,
            "text": doc,
            "metadata": meta,
            "score": float(1 - dist),   # cosine similarity
            "retrieval": "dense",
        })
    return hits


def get_all_documents(collection_name: str = config.COLLECTION_NAME) -> list[dict]:
    """Every chunk with its text. Expensive: prefer list_sources()/has_source()."""
    return [
        {"id": i, "text": d, "metadata": m}
        for i, d, m in _scan(collection_name, ["documents", "metadatas"])
    ]


def list_sources(collection_name: str = config.COLLECTION_NAME) -> list[dict]:
    """[{"name", "chunks", "pages"}] per indexed source, without loading texts."""
    stats: dict[str, dict] = {}
    for _, _, meta in _scan(collection_name, ["metadatas"]):
        meta = meta or {}
        entry = stats.setdefault(meta.get("source", "unknown"), {"chunks": 0, "pages": set()})
        entry["chunks"] += 1
        if meta.get("page") is not None:
            entry["pages"].add(meta["page"])
    return [{"name": n, "chunks": s["chunks"], "pages": len(s["pages"])}
            for n, s in sorted(stats.items())]


def has_source(source: str, collection_name: str = config.COLLECTION_NAME) -> bool:
    found = get_collection(collection_name).get(where={"source": source}, limit=1, include=[])
    return bool(found["ids"])


def delete_by_source(source: str, collection_name: str = config.COLLECTION_NAME) -> int:
    return delete_stale_chunks(source, (), collection_name)


def delete_stale_chunks(
    source: str,
    keep_ids: Iterable[str],
    collection_name: str = config.COLLECTION_NAME,
) -> int:
    """Delete the chunks of `source` whose id is not in keep_ids."""
    _claim_writer(collection_name)
    col   = get_collection(collection_name)
    keep  = set(keep_ids)
    stale = [i for i in col.get(where={"source": source}, include=[])["ids"] if i not in keep]
    for i in range(0, len(stale), _DELETE_BATCH):
        col.delete(ids=stale[i:i + _DELETE_BATCH])
    return len(stale)


def collection_stats(collection_name: str = config.COLLECTION_NAME) -> dict:
    col = get_collection(collection_name)
    return {"total_chunks": col.count(), "collection": collection_name}


def verify_collection(collection_name: str = config.COLLECTION_NAME,
                      sample: int | None = None) -> dict:
    """
    Check that stored vectors can actually be read: a damaged index still counts
    its rows but fails on their vectors. `sample` checks that many random rows
    (cheap enough for a health probe); None checks them all.

    Returns {"rows", "checked", "unreadable", "ok"}.
    """
    col  = get_collection(collection_name)
    rows = col.count()
    if sample is not None:
        ids = []
        for _ in range(min(sample, rows)):
            r = col.get(limit=1, offset=random.randrange(rows), include=[])
            ids.extend(r["ids"])
    else:
        ids = [i for i, _, _ in _scan(collection_name, [])]
    unreadable = 0
    for i in range(0, len(ids), _VERIFY_BATCH):
        batch = ids[i:i + _VERIFY_BATCH]
        try:
            col.get(ids=batch, include=["embeddings"])
        except Exception:
            for one in batch:            # find the damaged rows one by one
                try:
                    col.get(ids=[one], include=["embeddings"])
                except Exception:
                    unreadable += 1
    if ids and not unreadable:
        try:   # the search path can fail even when rows read back
            probe = col.get(ids=ids[:1], include=["embeddings"])["embeddings"][0]
            col.query(query_embeddings=[list(probe)], n_results=1, include=[])
        except Exception:
            unreadable = max(unreadable, 1)
    return {"rows": rows, "checked": len(ids), "unreadable": unreadable, "ok": unreadable == 0}


def _scan(collection_name: str, include: list[str]):
    """Yield (id, document | None, metadata | None), reading batch by batch."""
    col = get_collection(collection_name)
    offset = 0
    while True:
        r = col.get(include=include, limit=_READ_BATCH, offset=offset)
        ids = r["ids"]
        docs  = r["documents"] if "documents" in include else [None] * len(ids)
        metas = r["metadatas"] if "metadatas" in include else [None] * len(ids)
        yield from zip(ids, docs, metas, strict=True)
        if len(ids) < _READ_BATCH:
            return
        offset += len(ids)
