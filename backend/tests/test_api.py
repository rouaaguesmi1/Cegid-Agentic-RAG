"""API contract: what each endpoint returns to a legitimate user."""
import uuid

import pytest
from fastapi.testclient import TestClient

import api.routes as routes
from main import app

API = "/api/v1"
client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(scope="module")
def auth():
    r = client.post(f"{API}/auth/register",
                    json={"username": f"api-{uuid.uuid4().hex[:8]}", "password": "a-good-password"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_health_is_public():
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/db").status_code == 200


def test_prometheus_metrics():
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "rag_request_count_total" in r.text


def test_metrics_require_login_and_cap_limit(auth):
    assert client.get(f"{API}/metrics", headers=auth).status_code == 200
    assert client.get(f"{API}/metrics/history?limit=100000", headers=auth).status_code == 422


def test_query_passes_user_and_scope_to_the_engine(monkeypatch, auth):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return {"answer": "ok", "mode": "classic", "request_id": "r1", "chunks": []}

    monkeypatch.setattr(routes, "execute", fake)
    r = client.post(f"{API}/query", json={"query": "hello", "session_id": str(uuid.uuid4())}, headers=auth)
    assert r.status_code == 200 and r.json()["answer"] == "ok"
    me = client.get(f"{API}/chats", headers=auth).json()[0]["user_id"]
    assert seen["user_id"] == me
    assert seen["metadata_filter"] == {"source": {"$in": ["__none__"]}}


def test_engine_errors_do_not_leak_details(monkeypatch, auth):
    monkeypatch.setattr(routes, "execute",
                        lambda **kw: {"error": "secret C:/path sk-123", "mode": "classic"})
    r = client.post(f"{API}/query", json={"query": "hello", "session_id": str(uuid.uuid4())}, headers=auth)
    assert r.status_code == 500
    assert "secret" not in r.text and "reference" in r.text


def test_unhandled_errors_do_not_leak_details(monkeypatch, auth):
    def boom(**kw):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(routes, "execute", boom)
    r = client.post(f"{API}/query", json={"query": "hello", "session_id": str(uuid.uuid4())}, headers=auth)
    assert r.status_code == 500 and "secret" not in r.text and r.json()["request_id"]


def test_shap_is_honestly_unavailable(auth):
    assert client.get(f"{API}/explain/1?type=shap&document=x", headers=auth).status_code == 501
    assert client.get(f"{API}/explain/1", headers=auth).status_code == 400


def test_system_health(auth):
    r = client.get(f"{API}/system/health", headers=auth)
    assert r.status_code == 200 and "total_chunks" in r.json()


def test_note_pdf(auth):
    content = "# Title\n**bold _nested** text_ & <b>\n- item"
    note = client.post(f"{API}/notes", json={"title": "My / note", "content": content}, headers=auth).json()
    r = client.get(f"{API}/notes/{note['id']}/pdf", headers=auth)
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF-")
