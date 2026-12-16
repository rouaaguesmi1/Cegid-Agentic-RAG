"""POST /query/stream: the same answer as /query, delivered as Server-Sent Events."""
import asyncio
import json
import threading
import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import api.routes as routes
import config
import core.generate.generator as generator
import core.retrieval.hybrid as hybrid
import engine.executor as executor
from core import events
from core.files import file_meta
from core.memory.conversation import get_full_history
from infra.cache import query_cache
from main import app

API = "/api/v1"
client = TestClient(app, raise_server_exceptions=False)
TOKENS = ["The ", "answer ", "is ", "W1 (a.pdf, p. 1)."]


def new_user():
    r = client.post(f"{API}/auth/register",
                    json={"username": f"s-{uuid.uuid4().hex[:8]}", "password": "long enough pw"})
    assert r.status_code == 200, r.text
    return r.json()


def auth(user):
    return {"Authorization": f"Bearer {user['token']}"}


def parse_sse(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.split("\n\n"):
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        if not lines:
            continue
        event = next(line[7:] for line in lines if line.startswith("event: "))
        data = json.loads(next(line[6:] for line in lines if line.startswith("data: ")))
        out.append((event, data))
    return out


class FakeLLM:
    """Streams TOKENS for answers; can fail, or wait for a signal mid-answer."""
    def __init__(self):
        self.fail = False
        self.gate = None             # threading.Event to wait on after the first token
        self.answers = 0

    def __call__(self, messages, max_tokens, json_mode=False, on_token=None):
        if self.fail:
            raise RuntimeError("provider down: secret details")
        self.answers += 1
        for i, t in enumerate(TOKENS):
            if on_token:
                on_token(t)
            if i == 0 and self.gate is not None:
                self.gate.wait(5)
        return "".join(TOKENS)


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    query_cache.clear()
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(generator, "_openai_generate", fake)
    monkeypatch.setattr(hybrid, "hybrid_retrieve", lambda q, top_k=5, metadata_filter=None, **_: [
        {"text": "W1 is the warehouse code.", "metadata": {"source": "a.pdf", "page": 1},
         "score": 0.9}])
    monkeypatch.setattr(executor, "log_rag_metrics", lambda **k: None)
    monkeypatch.setattr(file_meta, "get_all", lambda user_id=None: [{"filename": "a.pdf"}])
    return fake


def stream(user, query="What is W1?", session=None):
    body = {"query": query, "mode": "classic", "session_id": session or str(uuid.uuid4())}
    r = client.post(f"{API}/query/stream", json=body, headers=auth(user))
    return r, body["session_id"]


def test_stream_sends_meta_tokens_then_the_query_json(llm):
    user = new_user()
    r, session = stream(user)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    # Without no-transform, the Next.js proxy gzips the stream and buffers it.
    assert "no-transform" in r.headers["cache-control"]
    assert r.headers["x-accel-buffering"] == "no" and "content-encoding" not in r.headers
    evs = parse_sse(r.text)
    names = [e for e, _ in evs]
    assert names[0] == "meta" and names[-1] == "final"
    assert {"retrieving", "generating"} <= {d["stage"] for e, d in evs if e == "status"}
    tokens = "".join(d["text"] for e, d in evs if e == "token")
    final = evs[-1][1]
    assert tokens == final["answer"] == "".join(TOKENS)
    assert final["request_id"] == evs[0][1]["request_id"]
    assert final["mode"] == evs[0][1]["mode"] == "classic"
    assert "_context_chunks" not in final and final["chunks"]
    assert [m["role"] for m in get_full_history(session)] == ["user", "assistant"]


def test_stream_and_query_return_the_same_fields(llm):
    user = new_user()
    final = parse_sse(stream(user, "first question")[0].text)[-1][1]
    plain = client.post(f"{API}/query", json={"query": "second question", "mode": "classic"},
                        headers=auth(user)).json()
    assert set(final) == set(plain)


def test_cache_hit_streams_meta_and_final_only(llm):
    user = new_user()
    stream(user)
    r, session = stream(user)
    names = [e for e, _ in parse_sse(r.text)]
    assert names == ["meta", "final"]
    assert parse_sse(r.text)[-1][1]["cached"] is True
    assert llm.answers == 1
    assert len(get_full_history(session)) == 2          # cached answers are saved too


def test_errors_are_generic_and_nothing_is_saved(llm):
    llm.fail = True
    user = new_user()
    r, session = stream(user)
    evs = parse_sse(r.text)
    assert evs[-1][0] == "error"
    assert "secret" not in r.text and "reference" in evs[-1][1]["detail"]
    assert get_full_history(session) == []


def test_stream_has_the_same_access_checks(llm):
    alice, bob = new_user(), new_user()
    _, session = stream(alice)
    r, _ = stream(bob, session=session)
    assert r.status_code == 403
    assert client.post(f"{API}/query/stream", json={"query": "x"}).status_code == 401
    r = client.post(f"{API}/query/stream", json={"query": "x", "mode": "nope"}, headers=auth(alice))
    assert r.status_code == 400


def test_client_disconnect_stops_generation_and_saves_nothing(llm):
    user = new_user()
    session = str(uuid.uuid4())
    req = routes.QueryReq(query="What is W1?", mode="classic", session_id=session)
    fake_request = SimpleNamespace(headers={}, state=SimpleNamespace(),
                                   is_disconnected=lambda: asyncio.sleep(0, result=False))
    args = routes._prepare_query(req, fake_request, user)
    llm.gate = threading.Event()
    finished = threading.Event()
    original = executor.execute

    def tracked(**kw):
        try:
            return original(**kw)
        finally:
            finished.set()
    routes.execute = tracked
    try:
        async def consume():
            gen = routes._answer_events(args, fake_request, user)
            seen = []
            async for chunk in gen:
                seen.append(chunk)
                if chunk.startswith("event: token"):
                    break                    # the client goes away mid-answer
            await gen.aclose()
            return seen
        seen = asyncio.run(consume())
        llm.gate.set()                       # let the model produce the next token
        assert finished.wait(10)
    finally:
        routes.execute = original
    assert any(c.startswith("event: meta") for c in seen)
    assert get_full_history(session) == []   # no half answer, no question either


def test_cancelled_is_not_swallowed_by_fallbacks(llm):
    def sink(event, data):
        if event == "token":
            raise events.Cancelled()
    with events.listen(sink), pytest.raises(events.Cancelled):
        generator.generate("q", [], [], language="en")


def test_openai_streaming_collects_deltas(monkeypatch):
    def chunk(text, finish=None):
        return SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content=text), finish_reason=finish)])
    closed = []

    class Stream(list):
        def close(self):
            closed.append(True)
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: Stream([chunk("He"), SimpleNamespace(choices=[]),
                                    chunk("llo", "stop")]) if kw.get("stream") else None)))
    monkeypatch.setattr(generator, "_openai_client", lambda: fake)
    got = []
    assert generator._openai_generate([], 10, on_token=got.append) == "Hello"
    assert got == ["He", "llo"] and closed


def test_ollama_streaming_reads_json_lines(monkeypatch):
    lines = [{"message": {"content": "Bon"}}, {"message": {"content": "jour"}}, {"done": True}]

    def handler(request):
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    got = []
    assert generator._ollama_generate([], 10, on_token=got.append) == "Bonjour"
    assert got == ["Bon", "jour"]


def test_no_tokens_without_a_listener(llm):
    # /query and scripts: generation does not stream.
    seen = []
    generator.generate("q", [], [], language="en")
    assert seen == [] and llm.answers == 1
