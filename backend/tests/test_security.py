"""Every test here reproduces a hole that used to exist."""
import hashlib
import uuid

import pytest
from fastapi.testclient import TestClient

import api.routes as routes
import config
from core.auth import users
from core.auth.sessions import _hash, create_session
from core.files import file_meta
from core.images import image_store
from infra.db import db
from infra.vector_store import get_collection, upsert_chunks
from main import app

API = "/api/v1"
PW = "correct horse battery"
PDF = b"%PDF-1.4 "
client = TestClient(app, raise_server_exceptions=False)


def call(method, path, who=None, **kw):
    headers = {"Authorization": f"Bearer {who['token']}"} if who else {}
    return client.request(method, API + path, headers=headers, **kw)


def new_user(prefix="u"):
    name = f"{prefix}-{uuid.uuid4().hex[:8]}"
    r = client.post(f"{API}/auth/register", json={"username": name, "password": PW})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def alice():
    return new_user("alice")


@pytest.fixture
def bob():
    return new_user("bob")


@pytest.fixture(scope="module")
def admin():
    user = users.register("admin", PW)
    return {**user, "token": create_session(user["id"])}


@pytest.fixture(autouse=True)
def fake_ingest(monkeypatch):
    """Index the file's bytes as a single chunk, as the real pipeline would index its text."""
    def ingest(path, source_name):
        text = path.read_bytes().decode("latin-1")
        if "EXPLODE" in text:
            upsert_chunks([{"id": f"{source_name}-partial", "text": "partial",
                            "metadata": {"source": source_name, "page": 1}}], [[0.1] * 4])
            raise RuntimeError("secret path C:/server")
        n = 0 if "NOTEXT" in text else 1
        if n:
            cid = hashlib.md5((source_name + text).encode(), usedforsecurity=False).hexdigest()
            upsert_chunks([{"id": cid, "text": text,
                            "metadata": {"source": source_name, "page": 1}}], [[0.1] * 4])
        return {"source": source_name, "chunks_stored": n, "tables": 0, "pages_processed": 1, "errors": []}
    monkeypatch.setattr(routes, "ingest_pdf", ingest)


def upload(who, name, body=b"hello"):
    return call("POST", "/upload", who, files={"file": (name, PDF + body, "application/pdf")})


def unique_pdf():
    return f"doc-{uuid.uuid4().hex[:8]}.pdf"


def indexed(name):
    return get_collection().get(where={"source": name})["documents"]


# ── Tokens and passwords ──────────────────────────────────────────

def test_username_id_and_email_are_not_tokens(alice):
    for guess in (alice["username"], alice["id"], alice["email"], _hash(alice["token"]), ""):
        assert call("GET", "/chats", {"token": guess}).status_code == 401
    assert call("GET", "/chats", alice).status_code == 200


def test_token_is_stored_hashed_and_expires(alice):
    with db._get_connection() as conn:
        rows = [r["token_hash"] for r in conn.execute("SELECT token_hash FROM sessions")]
        assert _hash(alice["token"]) in rows and alice["token"] not in rows
        conn.execute("UPDATE sessions SET expires_at = 0 WHERE token_hash = ?", (_hash(alice["token"]),))
    assert call("GET", "/chats", alice).status_code == 401


def test_logout_revokes_only_that_session(alice):
    other = client.post(f"{API}/auth/login", json={"username": alice["username"], "password": PW}).json()
    assert call("POST", "/auth/logout", alice).status_code == 200
    assert call("GET", "/chats", alice).status_code == 401
    assert call("GET", "/chats", other).status_code == 200


def test_password_change_revokes_other_sessions(alice):
    other = client.post(f"{API}/auth/login", json={"username": alice["username"], "password": PW}).json()
    body = {"username": alice["username"], "old_password": PW, "new_password": "short"}
    assert call("POST", "/auth/change-password", alice, json=body).status_code == 422
    body["new_password"] = "another good password"
    assert call("POST", "/auth/change-password", alice, json=body).status_code == 200
    assert call("GET", "/chats", alice).status_code == 200
    assert call("GET", "/chats", other).status_code == 401


def test_legacy_hash_is_upgraded_on_login(alice):
    legacy = hashlib.sha256(b"old").hexdigest()

    def stored():
        with db._get_connection() as conn:
            return conn.execute("SELECT password_hash FROM users WHERE id = ?",
                                (alice["id"],)).fetchone()["password_hash"]
    with db._get_connection() as conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (legacy, alice["id"]))
    assert users.login(alice["username"], "wrong") is None
    assert users.login(alice["username"], legacy) is None
    assert stored() == legacy
    assert users.login(alice["username"], "old")
    assert stored().startswith("$2")
    assert users.login(alice["username"], "old")


def test_long_passwords_are_fully_checked():
    name = f"long-{uuid.uuid4().hex[:8]}"
    users.register(name, "x" * 80 + "A")
    assert users.login(name, "x" * 80 + "B") is None
    assert users.login(name, "x" * 80 + "A")


def test_login_is_throttled(alice):
    body = {"username": alice["username"], "password": "wrong"}
    codes = [client.post(f"{API}/auth/login", json=body).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_registration_rules(admin):
    def reg(u, p=PW):
        return client.post(f"{API}/auth/register", json={"username": u, "password": p}).status_code
    assert reg("valid-name", "short") == 422
    for bad in ("a", "with space", "../x", "a@b.c", "x" * 40, "default"):
        assert reg(bad) == 422
    assert reg("admin") == 409


# ── Endpoints without login ───────────────────────────────────────

PUBLIC = {"/auth/login", "/auth/register", "/help/overview"}


def test_every_other_endpoint_requires_login():
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith(API) or path[len(API):] in PUBLIC:
            continue
        url = path.replace("{", "").replace("}", "")
        for method in methods:
            # Send well-formed bodies where possible: 422 would hide a missing check.
            assert client.request(method.upper(), url).status_code == 401, (method, path)
            checked += 1
    assert checked > 30


# ── Filenames ─────────────────────────────────────────────────────

TRAVERSAL = ["..%2F..%2F.env", "..%5C..%5C.env", "..%2Fsecret.pdf", "..%5Csecret.pdf",
             "C%3A%5CWindows%5Cx.pdf", "%2Fetc%2Fx.pdf", "a.pdf%3Astream.pdf", "NUL.pdf", "..pdf"]


@pytest.mark.parametrize("name", TRAVERSAL)
def test_traversal_is_rejected_on_read_and_delete(name, admin):
    (config.DATA_DIR / "secret.pdf").write_bytes(b"outside")
    for method, path in (("GET", f"/files/{name}/download"), ("GET", f"/files/{name}/images"),
                         ("DELETE", f"/files/{name}"), ("DELETE", f"/sources/{name}")):
        r = call(method, path, admin)
        assert r.status_code == 400, (method, path, r.text)
    assert (config.DATA_DIR / "secret.pdf").exists()


@pytest.mark.parametrize("name", ["../../evil.pdf", "..\\..\\evil.pdf", "/evil.pdf",
                                  "a:b.pdf", "con.pdf", ".pdf", "evil.exe"])
def test_traversal_is_rejected_on_upload(name, alice):
    before = set(config.DATA_DIR.parent.rglob("*evil*"))
    assert upload(alice, name).status_code in (400, 422)
    assert set(config.DATA_DIR.parent.rglob("*evil*")) == before


def test_absolute_windows_path_is_reduced_to_its_name(alice):
    # The multipart parser itself keeps only the last part of "C:\\..." names.
    stem = uuid.uuid4().hex[:8]
    r = upload(alice, f"C:\\{stem}.pdf")
    assert r.status_code == 400 or (config.UPLOAD_DIR / f"{stem}.pdf").exists()


def test_image_records_cannot_point_outside(alice):
    (config.DATA_DIR / "outside.png").write_bytes(b"x")
    name = unique_pdf()
    upload(alice, name)
    image_store.save_list(config.IMAGES_META, [{"id": "evil", "source": name, "page": 1,
                                                "path": "images/../outside.png", "width": 1, "height": 1}])
    assert call("GET", "/images/evil", alice).status_code == 404


# ── Upload ────────────────────────────────────────────────────────

def test_upload_rejects_non_pdf_and_oversize(alice, monkeypatch):
    r = call("POST", "/upload", alice, files={"file": ("x.pdf", b"MZ not a pdf", "application/pdf")})
    assert r.status_code == 400
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    assert upload(alice, unique_pdf(), b"x" * (1024 * 1024 + 10)).status_code == 413
    assert upload(alice, unique_pdf(), b"x" * (3 * 1024 * 1024)).status_code == 413


def test_cannot_overwrite_someone_elses_file(alice, bob):
    name = unique_pdf()
    assert upload(alice, name, b"alice").status_code == 200
    assert upload(bob, name, b"bob").status_code == 409
    assert upload(bob, name.upper().replace(".PDF", ".pdf"), b"bob").status_code == 409
    assert (config.UPLOAD_DIR / name).read_bytes() == PDF + b"alice"


def test_new_content_replaces_the_old_version(alice):
    name = unique_pdf()
    assert upload(alice, name, b"v1").status_code == 200
    assert upload(alice, name, b"v1").json()["skipped"] is True
    r = upload(alice, name, b"v2")
    assert r.status_code == 200 and "skipped" not in r.json()
    assert indexed(name) == ["%PDF-1.4 v2"]
    assert (config.UPLOAD_DIR / name).read_bytes() == PDF + b"v2"


@pytest.mark.parametrize("body,status", [(b"EXPLODE", 500), (b"NOTEXT", 422)])
def test_failed_replacement_keeps_the_old_version(alice, body, status):
    name = unique_pdf()
    upload(alice, name, b"v1")
    r = upload(alice, name, body)
    assert r.status_code == status and "secret" not in r.text
    assert indexed(name) == ["%PDF-1.4 v1"]
    assert (config.UPLOAD_DIR / name).read_bytes() == PDF + b"v1"
    assert file_meta.get_file(name)["state"] == "ready"


def test_failed_first_upload_leaves_nothing(alice):
    name = unique_pdf()
    assert upload(alice, name, b"EXPLODE").status_code == 500
    assert indexed(name) == [] and not (config.UPLOAD_DIR / name).exists()
    assert file_meta.get_file(name) is None
    assert not list((config.UPLOAD_DIR / ".incoming").iterdir())


# ── Ownership ─────────────────────────────────────────────────────

def test_listing_files_does_not_take_them_over(alice, bob):
    name = unique_pdf()
    upload(alice, name)
    listed = call("GET", "/files", bob).json()
    assert name not in [f["filename"] for f in listed]
    assert file_meta.get_file(name)["user_id"] == alice["id"]
    assert call("GET", f"/files/{name}/download", bob).status_code == 403
    assert call("GET", f"/files/{name}/images", bob).status_code == 403
    assert call("DELETE", f"/files/{name}", bob).status_code == 403
    assert call("DELETE", f"/sources/{name}", bob).status_code == 403
    assert name not in [s["name"] for s in call("GET", "/sources", bob).json()]
    assert name not in [s["filename"] for s in call("GET", "/upload/all", bob).json()]
    assert call("GET", f"/upload/status/{name}", bob).json()["state"] == "unknown"
    assert call("GET", f"/files/{name}/download", alice).content == PDF + b"hello"


def test_shared_documents_are_readable_but_only_admins_change_them(alice, admin):
    name = unique_pdf()
    (config.UPLOAD_DIR / name).write_bytes(PDF)
    file_meta.upsert(name, 9, 1)
    assert call("GET", f"/files/{name}/download", alice).status_code == 200
    assert call("DELETE", f"/files/{name}", alice).status_code == 403
    assert upload(alice, name).status_code == 409
    assert upload(admin, name, b"new").status_code == 200
    assert file_meta.get_file(name)["user_id"] is None
    assert call("DELETE", f"/files/{name}", admin).status_code == 200
    assert not (config.UPLOAD_DIR / name).exists() and indexed(name) == []


def test_unregistered_files_are_admin_only(alice, admin):
    name = unique_pdf()
    (config.UPLOAD_DIR / name).write_bytes(PDF)
    upsert_chunks([{"id": name, "text": "t", "metadata": {"source": name, "page": 1}}], [[0.1] * 4])
    assert call("GET", f"/files/{name}/download", alice).status_code == 403
    assert upload(alice, name).status_code == 409
    assert call("GET", f"/files/{name}/download", admin).status_code == 200
    assert name in [f["filename"] for f in call("GET", "/files", admin).json()]
    assert file_meta.get_file(name) is None


def test_owner_can_delete(alice):
    name = unique_pdf()
    upload(alice, name)
    assert call("DELETE", f"/files/{name}", alice).json()["deleted_chunks"] == 1
    assert indexed(name) == [] and not (config.UPLOAD_DIR / name).exists()


# ── Chats, queries, feedback ──────────────────────────────────────

@pytest.fixture
def fake_engine(monkeypatch):
    calls = []

    def execute(**kw):
        calls.append(kw)
        return {"answer": "a", "mode": "classic", "request_id": str(uuid.uuid4()), "chunks": []}
    monkeypatch.setattr(routes, "execute", execute)
    return calls


def test_cannot_use_someone_elses_chat(alice, bob, fake_engine):
    chat = str(uuid.uuid4())
    q = {"query": "hi", "session_id": chat}
    assert call("POST", "/query", alice, json=q).status_code == 200
    assert call("POST", "/query", bob, json=q).status_code == 403
    r = client.post(f"{API}/query", json={"query": "hi"},
                    headers={"Authorization": f"Bearer {bob['token']}", "x-session-id": chat})
    assert r.status_code == 403
    assert len(fake_engine) == 1
    assert call("POST", "/chats", bob, json={"chat_id": chat}).status_code == 403
    assert call("GET", f"/chats/{chat}/messages", bob).status_code == 403
    assert call("DELETE", f"/chats/{chat}", bob).status_code == 403
    assert call("POST", "/session/clear", bob, json={"session_id": chat}).status_code == 403
    assert call("POST", "/notes", bob, json={"title": "t", "content": "c", "chat_id": chat}).status_code == 403


def test_queries_only_search_readable_documents(alice, bob, fake_engine):
    name = unique_pdf()
    upload(alice, name)
    call("POST", "/query", alice, json={"query": "hi"})
    call("POST", "/query", bob, json={"query": "hi"})
    assert name in fake_engine[0]["metadata_filter"]["source"]["$in"]
    assert name not in fake_engine[1]["metadata_filter"]["source"]["$in"]
    assert call("POST", "/query", bob, json={"query": "hi", "source_filter": name}).status_code == 403
    call("POST", "/query", alice, json={"query": "hi", "source_filter": name})
    assert fake_engine[2]["metadata_filter"] == {"source": name}


def test_feedback_only_on_own_answers(alice, bob, fake_engine):
    rid = call("POST", "/query", alice, json={"query": "hi"}).json()["request_id"]
    body = {"request_id": rid, "query": "hi", "response": "a", "rating": "up"}
    assert call("POST", "/feedback", bob, json=body).status_code == 404
    assert call("POST", "/feedback", alice, json=body).status_code == 200


def test_tickets_belong_to_the_token(alice, bob):
    call("POST", "/help/ticket", alice, json={"subject": "s", "message": "private", "user_id": bob["id"]})
    assert call("GET", f"/help/tickets/{alice['id']}", bob).json() == []
    assert len(call("GET", "/help/tickets/me", alice).json()) == 1


def test_redis_logs_are_admin_only(alice, admin):
    assert call("GET", "/monitoring/redis-logs", alice).status_code == 403
    assert call("GET", "/monitoring/redis-logs?lines=999999", admin).status_code == 422
    assert call("GET", "/monitoring/redis-logs", admin).status_code == 200


def test_connections_are_closed():
    import sqlite3
    with db._get_connection() as conn:
        conn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
