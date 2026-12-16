"""
FastAPI API routes.

Handlers are plain `def` on purpose: they call blocking code (LLMs, SQLite,
Chroma), so FastAPI runs them in its thread pool instead of on the event loop.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import OrderedDict, deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

import config
from core import events
from core.auth.sessions import create_session, resolve_session, revoke_other_sessions, revoke_session
from core.auth.users import (
    TooManyAttempts,
    change_password,
    get_user,
    is_admin,
    login,
    register,
    update_profile,
)
from core.files import documents, file_meta
from core.files.paths import UnsafeFilename, safe_pdf_name, upload_path
from core.images.image_store import get_image, get_image_path, get_images_for_pages, get_images_for_source
from core.language.translator import detect_language, translate_on_demand
from core.memory.conversation import get_chat_owner, get_or_create_chat
from core.notes.notes import auto_correct as notes_ac
from core.notes.notes import create as notes_create
from core.notes.notes import delete as notes_delete
from core.notes.notes import get_all as notes_get
from core.notes.notes import update as notes_update
from engine.executor import execute
from infra.cache import query_cache
from infra.db import db
from infra.vector_store import collection_stats
from ingestion.lifecycle import all_states, get_state, init_file, remove_file, set_state
from ingestion.pipeline import ingest_pdf
from observability.logger import log_feedback, new_request_id
from observability.metrics import aggregate_metrics, read_metrics

START_TIME = time.time()

_logger = logging.getLogger(__name__)
router = APIRouter()


# ── Authentication & authorization ────────────────────────────────
def get_current_user(request: Request) -> dict:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    user_id = resolve_session(token.strip()) if scheme.lower() == "bearer" else None
    user = get_user(user_id) if user_id else None
    if not user:
        raise HTTPException(401, "Not logged in, or the session has expired",
                            headers={"WWW-Authenticate": "Bearer"})
    request.state.token = token.strip()
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if not is_admin(user):
        raise HTTPException(403, "Administrator access required")
    return user


def _checked_name(filename: str) -> str:
    try:
        return safe_pdf_name(filename)
    except UnsafeFilename as e:
        raise HTTPException(400, str(e)) from e


def _readable_file(filename: str, user: dict) -> str:
    """Validate a filename and require read access to that document."""
    name = _checked_name(filename)
    record = file_meta.get_file(name)
    # Files without a record have no known owner: administrators only.
    allowed = file_meta.can_read(record, user["id"]) if record else is_admin(user)
    if not allowed:
        # The same answer whether or not it exists, so names do not leak.
        raise HTTPException(403, "Access denied")
    return name


def _can_modify(record: Optional[dict], user: dict) -> bool:
    owner = record.get("user_id") if record else None
    return owner == user["id"] if owner else is_admin(user)


def _deletable_file(filename: str, user: dict) -> str:
    name = _checked_name(filename)
    if not _can_modify(file_meta.get_file(name), user):
        raise HTTPException(403, "Only the owner, or an administrator for shared documents, "
                                 "can delete this document")
    return name


def _readable_sources(user: dict) -> list[str]:
    return [f["filename"] for f in file_meta.get_all(user_id=user["id"])]


def _require_own_chat(chat_id: str, user: dict, must_exist: bool = False) -> None:
    owner = get_chat_owner(chat_id)
    if owner is None and must_exist:
        raise HTTPException(404, "Chat not found")
    if owner is not None and owner != user["id"]:
        raise HTTPException(403, "Access denied")


def _open_chat(chat_id: str, user: dict, title: str = "New chat") -> None:
    """Create the chat if needed; refuse if it belongs to someone else."""
    get_or_create_chat(chat_id, user_id=user["id"], title=title)
    _require_own_chat(chat_id, user, must_exist=True)


def _server_error(message: str, exc: object, status: int = 500) -> HTTPException:
    """Log the details, and return an error that does not expose them."""
    ref = new_request_id()
    _logger.error("%s [%s]: %s", message, ref, exc,
                  exc_info=exc if isinstance(exc, BaseException) else None)
    return HTTPException(status, f"{message} (reference {ref})")


# Request ids recently issued to each user. Cached answers have no metrics row,
# so this is how feedback on them is checked.
_issued: OrderedDict[str, str] = OrderedDict()
_issued_lock = threading.Lock()


def _remember_request(request_id: str, user_id: str) -> None:
    with _issued_lock:
        _issued[request_id] = user_id
        while len(_issued) > 10_000:
            _issued.popitem(last=False)


def _request_owner(request_id: str) -> Optional[str]:
    with _issued_lock:
        if request_id in _issued:
            return _issued[request_id]
    with db._get_connection() as conn:
        row = conn.execute("SELECT user_id FROM rag_metrics WHERE request_id = ?",
                           (request_id,)).fetchone()
    return row["user_id"] if row else None


# ── Models ────────────────────────────────────────────────────────
class QueryReq(BaseModel):
    query:        str           = Field(..., min_length=1, max_length=8000)
    mode:         str           = "auto"
    session_id:   str           = Field(default_factory=lambda: str(uuid.uuid4()),
                                        min_length=1, max_length=128)
    source_filter:Optional[str] = None
    output_mode:  Literal["answer", "summary", "report"] = "answer"

class FeedbackReq(BaseModel):
    request_id: str; query: str; response: str
    rating: str; chunks: list[dict] = Field(default_factory=list)
    session_id: str = ""

class NoteCreateReq(BaseModel):
    title: str; content: str; chat_id: Optional[str] = None

class NoteUpdateReq(BaseModel):
    title: Optional[str] = None; content: Optional[str] = None

class UserRegReq(BaseModel):
    username: str; password: str; display_name: str = ""

class UserLoginReq(BaseModel):
    username: str; password: str

class ProfileUpdateReq(BaseModel):
    username: str; display_name: Optional[str] = None
    avatar: Optional[str] = None; preferences: Optional[dict] = None

class PwChangeReq(BaseModel):
    username: str; old_password: str; new_password: str

class TranslateReq(BaseModel):
    text: str = Field(..., max_length=20_000); target: str  # en|fr

class TTSReq(BaseModel):
    text: str = Field(..., min_length=1); voice: Optional[str] = None

class SuggestReq(BaseModel):
    query: str = ""; answer: str = ""; language: str = "en"

class SessionClearReq(BaseModel):
    session_id: str = ""

class TicketReq(BaseModel):
    subject: str = Field(..., max_length=200); message: str = Field(..., max_length=5000)
    category: str = Field("general", max_length=50)


# ── Query ─────────────────────────────────────────────────────────
_MODES = ("auto", "cegid", "agentic", "research", "analysis", "classic", "fast")


def _prepare_query(req: QueryReq, request: Request, user: dict) -> dict:
    """Checks shared by /query and /query/stream. Returns the execute() arguments."""
    if req.mode not in _MODES:
        raise HTTPException(400, f"Unknown mode. Must be one of: {', '.join(_MODES)}")

    session_id = (request.headers.get("x-session-id") or request.headers.get("session-id")
                  or req.session_id)
    if len(session_id) > 128:
        raise HTTPException(400, "Invalid session id")

    # Retrieval only ever sees documents this user may read.
    if req.source_filter:
        scope = {"source": _readable_file(req.source_filter, user)}
    else:
        scope = {"source": {"$in": _readable_sources(user) or ["__none__"]}}
    _open_chat(session_id, user)
    return dict(query=req.query, mode=req.mode, session_id=session_id, user_id=user["id"],
                metadata_filter=scope, output_mode=req.output_mode)


def _finish_query(result: dict, request: Request, user: dict) -> dict:
    request.state.rag_mode = result.get("mode", "unknown")
    if "error" in result:
        raise _server_error("The question could not be answered", result["error"])
    if result.get("request_id"):
        _remember_request(result["request_id"], user["id"])
    return result


@router.post("/query")
def query_ep(req: QueryReq, request: Request, user: dict = Depends(get_current_user)):
    return _finish_query(execute(**_prepare_query(req, request, user)), request, user)


@router.post("/query/stream")
async def query_stream_ep(req: QueryReq, request: Request,
                          user: dict = Depends(get_current_user)):
    """
    The same answer as /query, as Server-Sent Events:
    meta, then status and token events while it is produced, then final (the
    /query JSON) or error. Nothing is saved if the client disconnects first.
    """
    args = await run_in_threadpool(_prepare_query, req, request, user)
    return StreamingResponse(
        _answer_events(args, request, user),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


async def _answer_events(args: dict, request: Request, user: dict):
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    cancelled = threading.Event()
    done = object()

    def post(item) -> None:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except RuntimeError:          # the event loop has shut down
            cancelled.set()

    def sink(event: str, data: dict) -> None:
        if cancelled.is_set():
            raise events.Cancelled()
        post((event, data))

    def work() -> None:
        try:
            with events.listen(sink):
                result = execute(**args)
            try:
                payload = ("final", _finish_query(result, request, user))
            except HTTPException as e:
                payload = ("error", {"detail": e.detail, "request_id": result.get("request_id")})
        except events.Cancelled:
            _logger.info("Answer cancelled: the client disconnected")
            payload = None
        except Exception as e:      # execute() reports failures itself; this is a bug
            err = _server_error("The question could not be answered", e)
            payload = ("error", {"detail": err.detail, "request_id": None})
        if payload:
            post(payload)
        post(done)

    loop.run_in_executor(None, work)
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=1.0)
            except TimeoutError:
                if await request.is_disconnected():
                    break
                yield ": keep-alive\n\n"
                continue
            if item is done:
                break
            yield _sse(*item)
    finally:
        # Normal end, client gone, or this generator was cancelled. The worker
        # stops at its next event and saves nothing; there is no need to wait.
        cancelled.set()


# ── Upload & ingestion lifecycle ──────────────────────────────────
@router.post("/upload")
def upload_doc(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    name = _checked_name(file.filename or "")
    # Compare ignoring case: "Report.pdf" and "report.pdf" are one file on Windows.
    if existing := file_meta.find_collision(name):
        name = existing["filename"]
    try:
        with documents.exclusive(name):
            # Read ownership only once the name is held, so it cannot change under us.
            record = file_meta.find_collision(name)
            taken = record is not None or upload_path(name).exists()
            if taken and not _can_modify(record, user):
                raise HTTPException(409, "A document with this name already exists. "
                                         "Rename the file and try again.")
            return _ingest_upload(file, name, record, user)
    except documents.DocumentBusy:
        raise HTTPException(409, "This document is already being processed.") from None
    except documents.UploadRejected as e:
        raise HTTPException(e.status, e.message) from e


def _ingest_upload(file: UploadFile, name: str, record: Optional[dict], user: dict) -> dict:
    staged, size = documents.receive(file.file)
    if record and record.get("chunks") and documents.same_content(staged, upload_path(name)):
        staged.unlink(missing_ok=True)
        return {"source": name, "skipped": True, "chunks_stored": record["chunks"],
                "tables": record.get("tables", 0), "pages_processed": record.get("pages", 0),
                "state": "ready"}

    init_file(name, size)
    set_state(name, "processing", progress=40, user_id=user["id"])
    # A shared document stays shared when an administrator replaces it.
    owner = record.get("user_id") if record else user["id"]
    try:
        result = documents.store(staged, name, size, owner, ingest_pdf)
    except documents.UploadRejected as e:
        set_state(name, "error", error=e.message)
        raise
    except Exception as e:
        set_state(name, "error", error="Ingestion failed")
        raise _server_error("The document could not be processed", e) from e
    set_state(name, "ready", progress=100, chunks_stored=result["chunks_stored"],
              tables=result["tables"], pages=result["pages_processed"])
    # Extraction warnings can contain server paths: log them, do not return them.
    if result.get("errors"):
        _logger.warning("Ingestion warnings for %s: %s", name, result["errors"])
    return {**{k: v for k, v in result.items() if k != "errors"}, "state": "ready"}


def _visible_state(state: dict, user: dict) -> Optional[dict]:
    """Upload state, if this user started the upload or can read the document."""
    record = file_meta.get_file(state["filename"])
    if state.get("user_id") != user["id"] and not (record and file_meta.can_read(record, user["id"])):
        return None
    return {k: v for k, v in state.items() if k != "user_id"}


@router.get("/upload/status/{filename:path}")
def upload_status(filename: str, user: dict = Depends(get_current_user)):
    state = get_state(_checked_name(filename))
    return (state and _visible_state(state, user)) or {"filename": filename, "state": "unknown"}


@router.get("/upload/all")
def all_states_ep(user: dict = Depends(get_current_user)):
    return [v for s in all_states() if (v := _visible_state(s, user))]


@router.get("/files")
def list_files(user: dict = Depends(get_current_user)):
    files = [{**{k: v for k, v in f.items() if k != "user_id"},
              "shared": not f.get("user_id"), "can_delete": _can_modify(f, user)}
             for f in file_meta.get_all(user_id=user["id"])]
    if is_admin(user):
        known = {f["filename"] for f in file_meta.get_all()}
        files += [{"filename": s, "size_bytes": 0, "chunks": info["chunks"], "tables": 0,
                   "pages": info["pages"], "state": "unregistered", "shared": False,
                   "can_delete": True, "ingested_at": None, "updated_at": None}
                  for s, info in documents.indexed_sources().items() if s not in known]
    return files


@router.get("/files/{filename:path}/download")
def download_file(filename: str, user: dict = Depends(get_current_user)):
    name = _readable_file(filename, user)
    fpath = upload_path(name)
    if not fpath.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(str(fpath), media_type="application/pdf", filename=name)


def _delete_document(filename: str, user: dict) -> dict:
    name = _checked_name(filename)
    try:
        with documents.exclusive(name):
            _deletable_file(name, user)
            result = documents.delete(name)
    except documents.DocumentBusy:
        raise HTTPException(409, "This document is being processed. Try again shortly.") from None
    except PermissionError as e:
        raise _server_error("The document is in use and could not be deleted", e, status=409) from e
    remove_file(name)
    return result


@router.delete("/files/{filename:path}")
def delete_file(filename: str, user: dict = Depends(get_current_user)):
    return {"filename": filename, **_delete_document(filename, user)}


# ── PDF Images ────────────────────────────────────────────────────
@router.get("/files/{filename:path}/images")
def list_pdf_images(filename: str, pages: Optional[str] = None, user: dict = Depends(get_current_user)):
    """Return image metadata for a PDF, optionally filtered by page numbers."""
    name = _readable_file(filename, user)
    if pages:
        try:
            page_list = [int(p.strip()) for p in pages.split(",") if p.strip()]
        except ValueError:
            raise HTTPException(400, "pages must be comma-separated integers") from None
        images = get_images_for_pages(name, page_list)
    else:
        images = get_images_for_source(name)
    return [{"image_id": img["id"], "page": img["page"],
             "width": img["width"], "height": img["height"],
             "url": f"/api/backend/images/{img['id']}"} for img in images]


@router.get("/images/{image_id}")
def serve_image(image_id: str, user: dict = Depends(get_current_user)):
    """Serve a single extracted image by its ID."""
    record = get_image(image_id)
    if not record:
        raise HTTPException(404, "Image not found")
    _readable_file(record["source"], user)
    try:
        path = get_image_path(image_id)
    except UnsafeFilename:
        path = None
    if not path or not path.is_file():
        raise HTTPException(404, "Image not found")
    return FileResponse(str(path), media_type="image/png")


# ── Sources ───────────────────────────────────────────────────────
@router.get("/sources")
def list_sources(user: dict = Depends(get_current_user)):
    readable = set(_readable_sources(user))
    return [{"name": s, **info} for s, info in documents.indexed_sources().items() if s in readable]

@router.delete("/sources/{source_name:path}")
def del_source(source_name: str, user: dict = Depends(get_current_user)):
    # Removes the whole document: an unindexed PDF left on disk helps nobody.
    return {"source": source_name, **_delete_document(source_name, user)}


# ── Feedback ──────────────────────────────────────────────────────
@router.post("/feedback")
def feedback(req: FeedbackReq, user: dict = Depends(get_current_user)):
    if req.rating not in ("up","down"):
        raise HTTPException(400, "rating must be 'up' or 'down'")
    if _request_owner(req.request_id) != user["id"]:
        raise HTTPException(404, "Answer not found")
    if req.session_id:
        _require_own_chat(req.session_id, user)
    log_feedback(request_id=req.request_id, query=req.query,
                 response=req.response, rating=req.rating, chunks=req.chunks,
                 session_id=req.session_id, user_id=user["id"])
    return {"status": "ok"}


# ── Notes CRUD ────────────────────────────────────────────────────
@router.get("/notes")
def get_notes(user: dict = Depends(get_current_user)):
    return notes_get(user["id"])

@router.post("/notes")
def create_note(b: NoteCreateReq, user: dict = Depends(get_current_user)):
    if b.chat_id:
        _require_own_chat(b.chat_id, user, must_exist=True)
    return notes_create(b.title, b.content, user["id"], b.chat_id)

@router.put("/notes/{note_id}")
def update_note(note_id: str, b: NoteUpdateReq, user: dict = Depends(get_current_user)):
    content = notes_ac(b.content) if b.content else b.content
    n = notes_update(note_id, b.title, content, user["id"])
    if not n: raise HTTPException(404, "Note not found")
    return n

@router.delete("/notes/{note_id}")
def delete_note(note_id: str, user: dict = Depends(get_current_user)):
    if not notes_delete(note_id, user["id"]): raise HTTPException(404, "Note not found")
    return {"deleted": note_id}


# ── Reports & PDF Compilation ─────────────────────────────────────
@router.get("/reports")
def get_reports(user: dict = Depends(get_current_user), chat_id: Optional[str] = None):
    user_id = user["id"]
    with db._get_connection() as conn:
        if chat_id:
            cur = conn.execute(
                "SELECT * FROM reports WHERE user_id = ? AND chat_id = ? ORDER BY created_at DESC",
                (user_id, chat_id),
            )
        else:
            cur = conn.execute(
                "SELECT * FROM reports WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            )
        return [dict(r) for r in cur.fetchall()]


def _markdown_pdf(title: str, content: str) -> FileResponse:
    from tools.pdf_generator import compile_markdown_to_pdf
    fd, tmp = tempfile.mkstemp(prefix="rag_", suffix=".pdf")
    os.close(fd)
    pdf_path = Path(tmp)
    try:
        compile_markdown_to_pdf(markdown_text=content, output_path=pdf_path, title=title)
    except Exception as e:
        pdf_path.unlink(missing_ok=True)
        raise _server_error("The PDF could not be generated", e) from e
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*\s]+', "_", title).strip("_")[:100] or "document"
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=f"{name}.pdf",
                        background=BackgroundTask(pdf_path.unlink, missing_ok=True))


@router.get("/reports/{report_id}/pdf")
def download_report_pdf(report_id: str, user: dict = Depends(get_current_user)):
    with db._get_connection() as conn:
        row = conn.execute("SELECT title, content FROM reports WHERE id = ? AND user_id = ?",
                           (report_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Report not found")
    return _markdown_pdf(row["title"], row["content"])


@router.get("/notes/{note_id}/pdf")
def download_note_pdf(note_id: str, user: dict = Depends(get_current_user)):
    with db._get_connection() as conn:
        row = conn.execute("SELECT title, content FROM notes WHERE id = ? AND user_id = ?",
                           (note_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Note not found")
    return _markdown_pdf(row["title"], row["content"])


# ── Auth & Profile ────────────────────────────────────────────────
@router.post("/auth/register")
def reg(b: UserRegReq):
    # Otherwise the first stranger to register an admin name becomes the admin.
    if b.username.strip().lower() in config.ADMIN_USERNAMES:
        raise HTTPException(409, "This username is not available")
    try:
        user = register(b.username, b.password, b.display_name)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "This username is not available") from None
    except ValueError as e:
        raise HTTPException(409 if "already exists" in str(e) else 422, str(e)) from e
    return {**user, "token": create_session(user["id"])}

@router.post("/auth/login")
def log_in(b: UserLoginReq):
    try:
        u = login(b.username, b.password)
    except TooManyAttempts:
        raise HTTPException(429, "Too many failed logins. Try again in a few minutes.") from None
    if not u: raise HTTPException(401, "Invalid credentials")
    return {**u, "token": create_session(u["id"])}

@router.post("/auth/logout")
def log_out(request: Request, user: dict = Depends(get_current_user)):
    revoke_session(request.state.token)
    return {"status": "logged out"}

@router.get("/auth/profile/{username}")
def get_prof(username: str, user: dict = Depends(get_current_user)):
    if username.strip().lower() not in (user["username"], user["id"]):
        raise HTTPException(403, "Access denied")
    return user

@router.put("/auth/profile")
def upd_prof(b: ProfileUpdateReq, user: dict = Depends(get_current_user)):
    if b.username != user["username"]:
        raise HTTPException(403, "Cannot update another user's profile")
    u = update_profile(b.username, b.display_name, b.avatar, b.preferences)
    if not u: raise HTTPException(404, "User not found")
    return u

@router.post("/auth/change-password")
def chg_pw(b: PwChangeReq, request: Request, user: dict = Depends(get_current_user)):
    if b.username != user["username"]:
        raise HTTPException(403, "Access denied")
    try:
        changed = change_password(user["id"], b.old_password, b.new_password)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not changed:
        raise HTTPException(400, "Invalid current password")
    revoke_other_sessions(user["id"], keep_token=request.state.token)
    return {"status": "password changed"}


# ── Voice ─────────────────────────────────────────────────────────
_MAX_AUDIO_BYTES = 25 * 1024 * 1024     # Whisper's own limit

@router.post("/voice/stt")
def stt(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    if not config.OPENAI_API_KEY:
        raise HTTPException(503, "OPENAI_API_KEY not set")
    audio = file.file.read(_MAX_AUDIO_BYTES + 1)
    if len(audio) > _MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio is larger than 25 MB")
    from multimodal.voice import speech_to_text
    try:
        text = speech_to_text(audio, file.filename or "audio.webm")
    except Exception as e:
        raise _server_error("Speech recognition failed", e, status=502) from e
    return {"text": text, "language": detect_language(text)}

@router.post("/voice/tts")
def tts(b: TTSReq, user: dict = Depends(get_current_user)):
    if not config.OPENAI_API_KEY:
        raise HTTPException(503, "OPENAI_API_KEY not set")
    from multimodal.voice import TTS_MAX_CHARS, TTS_VOICES, text_to_speech
    voice = b.voice or config.OPENAI_TTS_VOICE
    if voice not in TTS_VOICES:
        raise HTTPException(400, f"voice must be one of: {', '.join(sorted(TTS_VOICES))}")
    try:
        mp3 = text_to_speech(b.text[:TTS_MAX_CHARS], voice)
    except Exception as e:
        raise _server_error("Speech synthesis failed", e, status=502) from e
    return Response(content=mp3, media_type="audio/mpeg")


# ── Translation ───────────────────────────────────────────────────
@router.post("/translate")
def translate(b: TranslateReq, user: dict = Depends(get_current_user)):
    if b.target not in ("en","fr"):
        raise HTTPException(400, "target must be en or fr")
    try:
        translated = translate_on_demand(b.text, b.target)
    except Exception as e:
        raise _server_error("Translation failed", e, status=502) from e
    return {"translated": translated, "target": b.target, "source": detect_language(b.text)}


# ── Suggestions ───────────────────────────────────────────────────
@router.post("/suggest")
def suggest(b: SuggestReq, user: dict = Depends(get_current_user)):
    from core.generate.generator import generate_agent_step
    try:
        raw = generate_agent_step(
            "You generate follow-up questions. Return only a JSON array of 4 strings.",
            f"Q: {b.query[:2000]} A: {b.answer[:500]}\n"
            f"Generate 4 short follow-up questions. Language: {b.language[:5]}.",
        )
        questions = json.loads(re.sub(r"```(?:json)?|```", "", raw).strip())
        questions = [q for q in questions if isinstance(q, str)]
    except Exception as e:
        _logger.warning("Suggestions unavailable: %s", e)
        questions = []
    return {"questions": questions[:4]}


# ── Session ───────────────────────────────────────────────────────
@router.post("/session/clear")
def clear_sess(b: SessionClearReq, user: dict = Depends(get_current_user)):
    from core.memory.conversation import clear_session
    _require_own_chat(b.session_id, user)
    clear_session(b.session_id)
    return {"status": "cleared", "session_id": b.session_id}


# ── Chat history ──────────────────────────────────────────────────
class ChatCreateReq(BaseModel):
    chat_id: Optional[str] = Field(None, min_length=1, max_length=128)
    title: str = Field("New chat", max_length=200)

@router.post("/chats")
def create_chat_ep(b: ChatCreateReq, user: dict = Depends(get_current_user)):
    chat_id = b.chat_id or str(uuid.uuid4())
    _open_chat(chat_id, user, b.title)
    return {"id": chat_id, "title": b.title}

@router.get("/chats")
def list_chats(user: dict = Depends(get_current_user)):
    from core.memory.conversation import get_all_user_chats
    return get_all_user_chats(user["id"])

@router.delete("/chats/{chat_id}")
def delete_chat_ep(chat_id: str, user: dict = Depends(get_current_user)):
    from core.memory.conversation import delete_chat
    _require_own_chat(chat_id, user)
    delete_chat(chat_id)
    return {"deleted": chat_id}

@router.get("/chats/{chat_id}/messages")
def get_chat_messages(chat_id: str, user: dict = Depends(get_current_user)):
    from core.memory.conversation import get_full_history
    _require_own_chat(chat_id, user)
    return get_full_history(chat_id)


# ── Stats & Metrics ───────────────────────────────────────────────
@router.get("/system/health")
def system_health(user: dict = Depends(get_current_user)):
    try:
        # 1. Gather database stats
        with db._get_connection() as conn:
            row = conn.execute("SELECT COUNT(*) as count FROM chats").fetchone()
            sessions_count = row["count"] if row else 0

            row_msg = conn.execute("SELECT COUNT(*) as count FROM messages").fetchone()
            messages_count = row_msg["count"] if row_msg else 0

            row_feedback = conn.execute("SELECT COUNT(*) as count FROM feedback").fetchone()
            feedback_count = row_feedback["count"] if row_feedback else 0

        # 2. Gather vector store stats
        v_stats = collection_stats()
        total_chunks = v_stats.get("total_chunks", 0)

        # 3. Gather process stats
        memory_usage_mb = cpu_percent = None    # null means "not measured"
        try:
            import psutil
            process = psutil.Process(os.getpid())
            memory_usage_mb = round(process.memory_info().rss / (1024 * 1024), 2)
            cpu_percent = round(process.cpu_percent(interval=0.1), 1)
        except Exception as e:
            _logger.debug("Process stats unavailable: %s", e)

        uptime_seconds = int(time.time() - START_TIME)

        # 4. Gather monitoring dependency status
        try:
            from infra.cache import redis_status
            redis_info = redis_status()
        except Exception as e:
            _logger.warning("Redis status failed: %s", e)
            redis_info = {"connected": False, "error": "Status unavailable"}

        try:
            from observability.mlflow import mlflow_status
            mlflow_info = mlflow_status(include_runs=True)
        except Exception as e:
            _logger.warning("MLflow status failed: %s", e)
            mlflow_info = {"available": False, "error": "Status unavailable"}

        return {
            "status": "healthy",
            "uptime_seconds": uptime_seconds,
            "memory_usage_mb": memory_usage_mb,
            "cpu_percent": cpu_percent,
            "total_chunks": total_chunks,
            "total_sessions": sessions_count,
            "total_messages": messages_count,
            "total_feedback": feedback_count,
            "cache_size": len(query_cache),
            "redis": redis_info,
            "mlflow": mlflow_info,
            "active_model": (config.OLLAMA_CHAT_MODEL if config.LLM_PROVIDER == "ollama"
                             else config.OPENAI_CHAT_MODEL),
            "provider": config.LLM_PROVIDER
        }
    except Exception as e:
        raise _server_error("System health is unavailable", e) from e

@router.get("/stats")
def stats(user: dict = Depends(get_current_user)):
    s = collection_stats(); s["cache_size"] = len(query_cache); return s

@router.get("/metrics")
def metrics(user: dict = Depends(get_current_user)):
    return aggregate_metrics(user_id=user["id"])

@router.get("/metrics/history")
def metrics_hist(limit: int = Query(50, ge=1, le=500), user: dict = Depends(get_current_user)):
    return read_metrics(limit, user_id=user["id"])

@router.get("/metrics/sessions")
def metrics_sessions(user: dict = Depends(get_current_user)):
    from observability.metrics import get_sessions_history
    return get_sessions_history(user_id=user["id"])

@router.get("/monitoring/redis-logs")
def redis_logs(lines: int = Query(200, ge=1, le=1000), user: dict = Depends(require_admin)):
    log_path = config.REDIS_LOG_PATH
    if not log_path.exists():
        return {"path": str(log_path), "lines": [],
                "message": "Redis log file not found. Start Redis with logfile pointing to this path."}
    with open(log_path, encoding="utf-8", errors="replace") as f:
        return {"path": str(log_path), "lines": list(deque(f, maxlen=lines))}


@router.get("/explain/{request_id}")
def get_explanation(request_id: str, query: str = Query("", max_length=2000),
                    document: str = Query("", max_length=5000), type: str = "lime",
                    user: dict = Depends(get_current_user)):
    if type == "shap":
        raise HTTPException(501, "SHAP explanations are not available: the answer model is remote, "
                                 "so its internals cannot be inspected.")
    if type != "lime":
        raise HTTPException(400, "type must be lime")
    if not query or not document:
        raise HTTPException(400, "query and document required for LIME")
    from core.explainability.shap_lime import explainability_engine
    try:
        return explainability_engine.explain_reranker(query, document)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except (ImportError, RuntimeError) as e:
        raise _server_error("Explanations are unavailable", e, status=503) from e


# ── Help & Support ────────────────────────────────────────────────
@router.get("/help/overview")
def help_overview():
    return {
        "system": "RAG Intelligence System",
        "description": "AI-powered assistant that answers questions about your documents.",
        "modes": {
            "classic": "Fast, deterministic. Best for factual questions.",
            "agentic": "Multi-step reasoning. Best for complex analysis.",
            "auto":    "Automatically selects the best mode.",
        },
        "features": ["PDF upload","Semantic search","FR/EN bilingual",
                     "Voice STT/TTS","Reports","Summaries","Notes","Feedback loop"],
    }

@router.post("/help/ticket")
def submit_ticket(b: TicketReq, user: dict = Depends(get_current_user)):
    ticket_id = str(uuid.uuid4())
    with db._get_connection() as conn:
        conn.execute(
            "INSERT INTO support_tickets (id, user_id, subject, message, category, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'open', ?)",
            (ticket_id, user["id"], b.subject, b.message, b.category,
             datetime.now(UTC).isoformat()),
        )
    return {"ticket_id": ticket_id, "status": "submitted"}


@router.get("/help/tickets/{user_id}")
def get_tickets(user_id: str, user: dict = Depends(get_current_user)):
    # The path parameter is kept for compatibility; the token decides whose tickets.
    with db._get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM support_tickets WHERE user_id = ? ORDER BY created_at DESC LIMIT 500",
            (user["id"],),
        ).fetchall()
    return [dict(r) for r in rows]
