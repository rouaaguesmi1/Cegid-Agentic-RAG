"""
Main FastAPI application entry point.
Run from the backend folder with:  uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

import config
from api.routes import router
from core.retrieval.bm25 import build_index
from infra.db import db
from observability.prometheus import record_rag_request

_logger = logging.getLogger(__name__)

_QUERY_PATHS = frozenset({"/api/v1/query", "/api/v1/query/stream"})


@asynccontextmanager
async def lifespan(app: FastAPI):
    # BaseException: ChromaDB Rust panics (pyo3 PanicException) bypass Exception.
    _logger.info("Building BM25 index from existing documents…")
    try:
        build_index()
        _logger.info("BM25 index ready.")
    except BaseException as e:
        _logger.warning("BM25 index build failed at startup (ChromaDB may not be ready): %s", e)
    if config.WARM_RERANKER:
        # Loading torch and the model takes tens of seconds: do it now, in the
        # background, rather than during the first user's question.
        from core.rerank.cross_encoder import _load_reranker
        threading.Thread(target=_load_reranker, name="reranker-warmup", daemon=True).start()
    yield
    _logger.info("Shutting down.")


app = FastAPI(
    title="RAG Intelligence System",
    description="Dual-mode RAG + Agentic reasoning over multimodal documents.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def prometheus_middleware(request, call_next):
    start = time.time()
    response = await call_next(request)
    if request.url.path in _QUERY_PATHS:
        # For the stream this is the time to the first byte; the mode is set by
        # the /query handler and is "unknown" for streams.
        record_rag_request(
            endpoint=request.url.path,
            mode=getattr(request.state, "rag_mode", "unknown"),
            status=str(response.status_code),
            latency_s=time.time() - start,
        )
    return response


@app.middleware("http")
async def upload_size_middleware(request, call_next):
    """Refuse oversized uploads before the body is read."""
    if request.url.path == "/api/v1/upload":
        length = request.headers.get("content-length", "")
        # 1 MB of slack for the multipart envelope
        if length.isdigit() and int(length) > (config.MAX_UPLOAD_MB + 1) * 1024 * 1024:
            return JSONResponse(
                status_code=413,
                content={"detail": f"File is larger than {config.MAX_UPLOAD_MB} MB."},
            )
    return await call_next(request)


@app.middleware("http")
async def session_middleware(request, call_next):
    session_id = request.headers.get("x-session-id") or request.headers.get("session-id")
    request.state.session_id = session_id or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["x-session-id"] = request.state.session_id
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")


@app.get("/health")
async def health():
    """Liveness: the process answers."""
    return {"status": "ok", "provider": config.LLM_PROVIDER}


@app.get("/health/db")
def health_db():
    try:
        with db._get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}
    except Exception as e:
        _logger.error("Database health check failed: %s", e)
        raise HTTPException(status_code=503, detail="Database unhealthy") from e


@app.get("/health/ready")
def health_ready():
    """
    Readiness: can questions be answered? 503 if the database or the vector store
    is unreachable. The reranker is reported but never loaded here: without it
    answers still work, with a lower-quality ranking.
    """
    from core.rerank.cross_encoder import reranker_status
    from infra.vector_store import verify_collection

    checks: dict[str, dict] = {}
    try:
        with db._get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        checks["database"] = {"ok": True}
    except Exception as e:
        _logger.error("Readiness: database failed: %s", e)
        checks["database"] = {"ok": False}
    try:
        # A damaged index still counts its rows, so read a sample of vectors back.
        health = verify_collection(sample=20)
        checks["vector_store"] = {"ok": health["ok"], "chunks": health["rows"],
                                  "unreadable_in_sample": health["unreadable"],
                                  "collection": config.COLLECTION_NAME}
        if not health["ok"]:
            _logger.error("Readiness: %d of %d sampled vectors unreadable in '%s': "
                          "rebuild the index with reingest.py", health["unreadable"],
                          health["checked"], config.COLLECTION_NAME)
    except BaseException as e:          # Chroma can raise Rust panics
        _logger.error("Readiness: vector store failed: %s", e)
        checks["vector_store"] = {"ok": False, "collection": config.COLLECTION_NAME}
    checks["reranker"] = {"ok": reranker_status()["state"] != "failed", **reranker_status()}

    ready = checks["database"]["ok"] and checks["vector_store"]["ok"]
    body = {"status": "ready" if ready else "not_ready", "checks": checks}
    return JSONResponse(status_code=200 if ready else 503, content=body)


@app.get("/metrics")
def prometheus_metrics():
    """Prometheus scrape endpoint: aggregates only, no per-user data."""
    try:
        from core.auth.sessions import count_active_sessions
        from infra.vector_store import collection_stats
        from observability.prometheus import (
            set_active_sessions,
            set_docs_indexed,
            set_mlflow_status,
            set_redis_status,
        )

        set_active_sessions(count_active_sessions())
        set_docs_indexed(collection_stats().get("total_chunks", 0))
        try:
            from infra.cache import redis_status
            status = redis_status()
            set_redis_status(status.get("connected", False), status.get("keys", 0))
        except Exception:
            set_redis_status(False, 0)
        try:
            from observability.mlflow import mlflow_status
            set_mlflow_status(mlflow_status().get("available", False))
        except Exception:
            set_mlflow_status(False)
    except Exception as e:
        _logger.warning("Failed to update dynamic Prometheus metrics: %s", e)

    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    request_id = str(uuid.uuid4())
    _logger.error("Unhandled exception [%s]: %s", request_id, exc, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error (reference {request_id})", "request_id": request_id},
    )
