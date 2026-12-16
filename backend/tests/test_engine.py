"""End-to-end engine tests with only the LLM and the search stubbed."""
import json
import uuid

import pytest

import config
import core.generate.generator as generator
import core.language.translator as translator
import core.retrieval.hybrid as hybrid
import engine.executor as executor
from core.memory.conversation import get_full_history, get_or_create_chat
from engine.modes.selector import select_mode
from infra.cache import query_cache
from infra.db import db


class World:
    """Records every search, LLM call and metrics call."""
    def __init__(self):
        self.searches, self.calls, self.metrics = [], [], []
        self.hits = lambda q: [chunk(f"evidence for {q}")]
        self.plans, self.answer, self.rewrite = [], "The answer.", None

    def retrieve(self, query, top_k=5, metadata_filter=None, **_):
        self.searches.append((query, metadata_filter))
        return self.hits(query)

    def llm(self, system, user, max_tokens, json_mode=False, stream=False):
        self.calls.append((system, user))
        if json_mode:
            return json.dumps(self.plans.pop(0)) if self.plans else "{}"
        if system.startswith("Rewrite"):
            if self.rewrite is None:
                raise RuntimeError("rewrite unavailable")
            return self.rewrite
        return self.answer(user) if callable(self.answer) else self.answer


def chunk(text, source="a.pdf", page=1, score=0.8):
    return {"text": text, "metadata": {"source": source, "page": page}, "score": score}


@pytest.fixture
def world(monkeypatch):
    w = World()
    query_cache.clear()
    monkeypatch.setattr(hybrid, "hybrid_retrieve", w.retrieve)
    monkeypatch.setattr(generator, "_call", w.llm)
    monkeypatch.setattr(executor, "log_rag_metrics", lambda **k: w.metrics.append(k))
    return w


def ensure_user(user_id):
    """The engine never creates accounts, so tests create theirs."""
    with db._get_connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, email, password_hash, created_at)"
            " VALUES (?, ?, ?, 'x', '2026-01-01')",
            (user_id, f"t-{user_id}", f"{user_id}@test"))
    return user_id


def new_chat(user):
    return get_or_create_chat(str(uuid.uuid4()), user_id=ensure_user(user))


def ask(query, user="alice", session=None, mode="classic", **kw):
    r = executor.execute(query=query, mode=mode, user_id=user,
                         session_id=session or new_chat(user), **kw)
    assert "error" not in r, r
    return r


def test_cache_hit_is_fast_path_and_still_saves_turns(world):
    ask("What is W1?")
    session = new_chat("alice")
    r = ask("What is W1?", session=session)
    assert r["cached"] is True
    assert len(world.searches) == 1
    saved = get_full_history(session)
    assert [m["role"] for m in saved] == ["user", "assistant"]
    assert saved[1]["cached"] is True


def test_cache_is_never_shared_between_users_or_document_scopes(world):
    ask("What is W1?", user="alice")
    assert ask("What is W1?", user="bob")["cached"] is False
    assert ask("What is W1?", metadata_filter={"source": "x.pdf"})["cached"] is False
    a = {"source": {"$in": ["x.pdf", "y.pdf"]}}
    b = {"source": {"$in": ["y.pdf", "x.pdf"]}}
    ask("What is W1?", metadata_filter=a)
    assert ask("What is W1?", metadata_filter=b)["cached"] is True


def test_cache_is_not_reused_after_the_index_changes(world, monkeypatch):
    import config
    from infra import vector_store
    rows = {"n": 10}
    monkeypatch.setattr(vector_store, "collection_stats", lambda: {"total_chunks": rows["n"]})
    ask("What is W1?")
    assert ask("What is W1?")["cached"] is True
    rows["n"] = 11                                   # a document was uploaded
    assert ask("What is W1?")["cached"] is False
    monkeypatch.setattr(config, "COLLECTION_NAME", "documents_v2")   # index switched
    assert ask("What is W1?")["cached"] is False


def test_cache_is_not_reused_after_a_prompt_changes(world, monkeypatch):
    from engine import executor
    ask("What is W1?")
    assert ask("What is W1?")["cached"] is True
    monkeypatch.setattr(executor, "_prompt_version", lambda: "edited")
    assert ask("What is W1?")["cached"] is False


def test_not_found_and_errors_are_not_cached(world, monkeypatch):
    world.hits = lambda q: []
    assert ask("What is W1?")["not_found"] is True
    world.hits = lambda q: [chunk("text")]
    world.answer = generator.NOT_FOUND["en"]
    r = ask("What is W1?")
    assert r["cached"] is False and r["not_found"] is True
    world.answer = "Now it works."
    assert ask("What is W1?")["answer"] == "Now it works."


def test_follow_up_is_rewritten_for_search(world):
    session = new_chat("alice")
    ask("What is the W1 parameter?", session=session)
    world.rewrite = "More details about the W1 parameter"
    ask("Tell me more about that", session=session)
    assert world.searches[-1][0] == "More details about the W1 parameter"
    assert "Tell me more about that" in world.calls[-1][1]


def test_follow_up_uses_original_question_when_rewrite_fails(world):
    session = new_chat("alice")
    ask("What is the W1 parameter?", session=session)
    ask("Tell me more about that", session=session)
    assert world.searches[-1][0] == "Tell me more about that"


@pytest.mark.parametrize("mode", ["agentic", "research"])
def test_agent_sees_every_search_and_respects_the_filter(world, mode):
    scope = {"source": {"$in": ["a.pdf"]}}
    world.hits = lambda q: [chunk(f"FOUND<{q}> " + "x" * 3000 + str(i)) for i in range(5)]
    world.plans = [
        {"thought": "t", "action": "retrieve", "action_input": "second search"},
        {"thought": "t", "action": "answer", "action_input": ""},
    ]
    r = ask("first search", mode=mode, metadata_filter=scope)

    planner_view = [u for s, u in world.calls if "search planner" in s][-1]
    assert "FOUND<first search>" in planner_view and "FOUND<second search>" in planner_view
    final_prompt = world.calls[-1][1]
    assert "FOUND<first search>" in final_prompt and "FOUND<second search>" in final_prompt
    assert world.searches == [("first search", scope), ("second search", scope)]
    assert [s["action"] for s in r["steps"]] == ["retrieve", "retrieve", "answer"]


def test_agent_stops_on_repeated_search_and_survives_bad_json(world):
    world.plans = [{"action": "retrieve", "action_input": "Same Question"}]
    ask("same question", mode="agentic")
    assert len(world.searches) == 1
    r = ask("another question", mode="agentic")      # planner returns {}
    assert r["answer"] == "The answer."


def test_agentic_report_is_a_report_and_is_saved_for_the_user(world):
    session = new_chat("alice")
    world.answer = "# Report"
    ask("W1", session=session, mode="agentic", output_mode="report")
    assert "report writer" in world.calls[-1][0]
    with db._get_connection() as conn:
        rows = conn.execute("SELECT * FROM reports WHERE chat_id = ?", (session,)).fetchall()
    assert [(r["user_id"], r["type"], r["version"]) for r in rows] == [("alice", "report", 1)]


def test_french_is_answered_directly_without_translation(world, monkeypatch):
    monkeypatch.setattr(translator, "translate_text", lambda *a: pytest.fail("translated"))
    r = ask("Comment configurer le magasin ?")
    assert r["language"] == "fr"
    assert world.searches[0][0] == "Comment configurer le magasin ?"
    assert "Write the answer in French" in world.calls[-1][1]


def test_on_demand_translation_uses_the_llm_by_default(world):
    world.answer = "Bonjour"
    assert translator.translate_on_demand("Hello, how are you?", "fr") == "Bonjour"


def test_metrics_logged_once_with_full_chunks_that_never_reach_the_api(world):
    world.hits = lambda q: [chunk("y" * 1000)]
    r = ask("What is W1?")
    assert len(world.metrics) == 1
    assert len(world.metrics[0]["retrieved_docs"][0]["text"]) == 1000
    assert not [k for k in r if k.startswith("_")]
    assert len(r["chunks"][0]["text"]) == 301


def test_context_stays_within_the_token_budget(world, monkeypatch):
    world.hits = lambda q: [chunk("z" * 20_000, page=i) for i in range(10)]
    ask("What is W1?", mode="analysis")
    assert len(world.calls[-1][1]) < config.MAX_CONTEXT_TOKENS * 4


def test_failures_return_an_error_and_save_nothing(world):
    def boom(q):
        raise RuntimeError("down")
    world.hits = boom
    session = new_chat("alice")
    r = executor.execute(query="What is W1?", mode="classic", session_id=session, user_id="alice")
    assert r["error"] == "down"
    assert get_full_history(session) == []


def test_cegid_is_logged_once_without_invented_confidence(world, monkeypatch):
    import engine.cegid_wrapper as wrapper
    monkeypatch.setattr(config, "FINE_TUNED_CEGID_ENABLED", True)
    monkeypatch.setattr(wrapper, "run_cegid_model", lambda *a, **k: "Cegid says so.")
    r = ask("cegid question", mode="cegid")
    assert (r["mode"], r["answer"], r["confidence"]) == ("cegid", "Cegid says so.", None)
    assert [m["model_used"] for m in world.metrics] == ["cegid-fine-tuned-rag"]
    summary = ask("cegid question", mode="cegid", output_mode="summary")
    assert summary["mode"] == "classic" and "notice" in summary


def test_select_mode(monkeypatch):
    assert select_mode("cegid w1", "cegid") == "classic"          # disabled
    assert select_mode("What is W1?") == "classic"
    assert select_mode("Compare W1 and W2") == "agentic"
    monkeypatch.setattr(config, "FINE_TUNED_CEGID_ENABLED", True)
    assert select_mode("What is Y2?") == "cegid"
    assert select_mode("What is Y2?", output_mode="report") == "classic"
