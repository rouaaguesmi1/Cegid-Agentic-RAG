from fastapi.testclient import TestClient

import core.rerank.cross_encoder as ce
import infra.vector_store as vs
from main import app

client = TestClient(app, raise_server_exceptions=False)


def test_ready_reports_each_dependency_without_loading_the_reranker(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("a probe must not load the model")
    monkeypatch.setattr(ce, "_load_locked", forbidden)
    r = client.get("/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["ok"] and body["checks"]["vector_store"]["ok"]
    assert body["checks"]["reranker"]["state"] in {"not_loaded", "loaded", "loading", "failed"}


def test_not_ready_when_the_vector_store_is_down(monkeypatch):
    def down(*a, **k):
        raise RuntimeError("chroma is gone")
    monkeypatch.setattr(vs, "verify_collection", down)
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["vector_store"]["ok"] is False
    assert "chroma is gone" not in r.text


def test_not_ready_when_stored_vectors_are_unreadable(monkeypatch):
    monkeypatch.setattr(vs, "verify_collection", lambda **k: {
        "rows": 100, "checked": 20, "unreadable": 7, "ok": False})
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["vector_store"]["unreadable_in_sample"] == 7
