import json
import uuid

import pytest

from eval.draft_questions import draft_row, sample_chunks
from eval.run_eval import InvalidQuestions, evaluate, load_questions, score_question
from infra.db import db
from observability import metrics as m


@pytest.fixture
def chat(monkeypatch):
    """A user with one chat; MLflow is silenced."""
    import observability.mlflow as tracking
    monkeypatch.setattr(tracking, "log_rag_run_to_mlflow", lambda record: None)
    user_id, chat_id = str(uuid.uuid4()), str(uuid.uuid4())
    with db._get_connection() as conn:
        conn.execute(
            "INSERT INTO users (id, username, email, password_hash, created_at) VALUES (?,?,?,?,?)",
            (user_id, user_id, f"{user_id}@test", "x", "2026-01-01"),
        )
        conn.execute(
            "INSERT INTO chats (id, user_id, title, created_at, updated_at) VALUES (?,?,?,?,?)",
            (chat_id, user_id, "t", "2026-01-01", "2026-01-01"),
        )
        conn.commit()
    return user_id, chat_id


def log(chat_id, **overrides):
    args = dict(
        request_id=str(uuid.uuid4()), session_id=chat_id, query="warehouse parameter?",
        retrieved_docs=[
            {"text": "The warehouse parameter is configured here",
             "metadata": {"source": "a.pdf"}, "score": 0.8},
            {"text": "Unrelated", "source": "b.pdf", "score": 0.4},
        ],
        final_answer="The warehouse parameter is configured",
        retrieval_latency_ms=100, generation_latency_ms=300,
        mode="classic", model_used="gpt-4o-mini", language="en",
    )
    return m.log_rag_metrics(**{**args, **overrides})


# ── Pure functions ────────────────────────────────────────────────

def test_retrieval_metrics():
    flags = [False, True, True, False]
    assert m.precision_at_k(flags, 3) == pytest.approx(2 / 3)
    assert m.precision_at_k([], 0) == 0.0
    assert m.recall_at_k(flags, 4, 3) == 0.5
    assert m.recall_at_k(flags, 0, 3) == 0.0
    assert m.mean_reciprocal_rank(flags) == 0.5
    assert m.mean_reciprocal_rank([False]) == 0.0


def test_grounding_is_plain_overlap():
    context = [{"text": "alpha1 bravo charlie"}]
    # Half of the words are supported: the old x1.5 multiplier would report 0.75.
    assert m.grounding_score("bravo zulu1", context) == 0.5
    assert m.grounding_score("Elephants drink water", context) == 0.0
    assert m.grounding_score("bravo", []) == 0.0
    assert m.grounding_score("", context) == 0.0


def test_grounding_ignores_accents_and_punctuation():
    context = [{"text": "Le paramétrage (général) de l'entrepôt."}]
    assert m.grounding_score("Parametrage général, entrepot !", context) == 1.0


@pytest.mark.parametrize("answer,expected", [
    ("I could not find relevant information in the available documents.", True),
    ("Je n'ai pas trouvé d'information pertinente dans les documents.", True),
    ("Je n’ai trouvé aucune information pertinente.", True),
    ("**I could not find relevant information in the available documents.**", True),
    ("The relevant information is on page 3.", False),
    # A real answer that also says one detail is missing is not a refusal.
    ("Le suivi des inventaires est amélioré par l'ajout de plusieurs fonctionnalités : "
     "création d'inventaires à date, photo de stock, valorisation. Pour la "
     "réinitialisation, je n'ai pas trouvé d'information pertinente dans les documents.",
     False),
])
def test_not_found_detection(answer, expected):
    assert m.is_not_found(answer) is expected


def test_cost_only_for_known_models():
    assert m.estimate_cost("gpt-4o-mini", 1_000_000, 0) == pytest.approx(0.15)
    assert m.estimate_cost("gpt-4o-mini-2024-07-18", 0, 1_000_000) == pytest.approx(0.60)
    assert m.estimate_cost("llama3", 1000, 1000) is None


# ── Storage and aggregation ───────────────────────────────────────

def test_live_metrics_round_trip(chat):
    user_id, chat_id = chat
    log(chat_id)
    row, = m.read_metrics(user_id=user_id)
    assert row["doc_sources"] == ["a.pdf", "b.pdf"]
    assert row["avg_similarity"] == pytest.approx(0.6)
    assert row["grounding"] == 1.0
    assert row["not_found"] is False
    assert row["cost"] > 0
    for fake in ("precision_at_k", "recall_at_k", "mrr", "hallucination_proxy", "uncertainty"):
        assert fake not in row


def test_aggregate_excludes_unmeasured_values(chat):
    user_id, chat_id = chat
    log(chat_id)
    log(chat_id, retrieved_docs=[], final_answer="I could not find relevant information.")
    agg = m.aggregate_metrics(user_id)
    assert agg["total_queries"] == 2
    assert agg["not_found_rate"] == 0.5
    assert agg["avg_grounding"] == 1.0      # the "not found" answer is not counted as 0
    assert agg["feedback_ratio"] is None
    assert agg["evaluation"] is None
    session, = m.get_sessions_history(user_id)
    assert session["total_queries"] == 2 and session["avg_grounding"] == 1.0


def test_old_rows_are_not_mixed_with_new_ones(chat):
    user_id, chat_id = chat
    log(chat_id)
    with db._get_connection() as conn:
        conn.execute(
            "INSERT INTO rag_metrics (id, user_id, session_id, request_id, query, mode, model, "
            "language, hallucination_proxy, avg_similarity, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("old" + chat_id, user_id, chat_id, "old" + chat_id, "q", "classic", "x", "en",
             0.1, 0.1, "2020-01-01"),
        )
        conn.commit()
    old = m.read_metrics(user_id=user_id)[-1]
    assert old["grounding"] is None and old["avg_similarity"] is None
    agg = m.aggregate_metrics(user_id)
    assert agg["total_queries"] == 2 and agg["avg_grounding"] == 1.0
    assert agg["not_found_rate"] == 0.0


def test_aggregate_without_data():
    agg = m.aggregate_metrics("nobody")
    assert agg["total_queries"] == 0 and agg["avg_similarity"] is None


def test_feedback_updates_only_own_request(chat):
    from observability.logger import log_feedback
    user_id, chat_id = chat
    request_id = log(chat_id)["request_id"]
    args = dict(request_id=request_id, query="q", response="r", chunks=[], session_id=chat_id)
    log_feedback(**args, rating="down", user_id="someone-else")
    assert m.aggregate_metrics(user_id)["feedback"]["down"] == 0
    log_feedback(**args, rating="down", user_id=user_id)
    log_feedback(**args, rating="up", user_id=user_id)
    assert m.aggregate_metrics(user_id)["feedback"] == {"up": 1, "down": 0, "none": 0}
    with db._get_connection() as conn:
        n = conn.execute("SELECT COUNT(*) FROM feedback WHERE request_id=?", (request_id,)).fetchone()[0]
    assert n == 1


def test_mlflow_failure_does_not_reach_the_request(monkeypatch):
    import observability.mlflow as tracking

    def boom(record):
        raise RuntimeError("tracking is down")

    monkeypatch.setattr(tracking, "HAS_MLFLOW", True)
    monkeypatch.setattr(tracking, "_log_run", boom)
    tracking.log_rag_run_to_mlflow({"request_id": "1"})
    tracking._pending.join()
    assert tracking._worker.is_alive()


def test_finetuning_export_skips_examples_without_context(chat, tmp_path):
    from core.generate.finetuning import generate_finetuning_dataset
    from observability.logger import log_feedback
    user_id, _ = chat
    chunk = {"text": "Set X to 1", "source": "a.pdf", "page": 2}
    for query, chunks, rating in [
        ("with context", [chunk], "up"), ("no context", [], "up"), ("disliked", [chunk], "down"),
    ]:
        log_feedback(request_id=str(uuid.uuid4()), query=query, response="Full answer",
                     rating=rating, chunks=chunks, user_id=user_id)
    out = tmp_path / "d.jsonl"
    generate_finetuning_dataset(out)
    text = out.read_text(encoding="utf-8")
    assert "with context" in text and "Set X to 1" in text and "Full answer" in text
    assert "no context" not in text and "disliked" not in text


# ── Offline evaluation ────────────────────────────────────────────

def hit(source, page):
    return {"text": "t", "metadata": {"source": source, "page": page}}


def test_score_question_counts_distinct_targets():
    hits = [hit("x.pdf", 1), hit("a.pdf", 2), hit("a.pdf", 2)]
    s = score_question(hits, [{"source": "a.pdf", "page": 2}, {"source": "b.pdf"}], k=3)
    assert s["recall_at_k"] == 0.5          # two chunks of one page count once
    assert s["precision_at_k"] == pytest.approx(2 / 3)
    assert s["mrr"] == 0.5 and s["hit_rate"] == 1.0


def test_evaluate_reports_by_language():
    questions = [
        {"question": "good", "language": "en", "relevant": [{"source": "a.pdf"}]},
        {"question": "mauvais", "language": "fr", "relevant": [{"source": "b.pdf"}]},
    ]
    r = evaluate(questions, lambda q, k: [hit("a.pdf", 1)], k=1)
    assert r["hit_rate"] == 0.5 and r["n_questions"] == 2
    assert r["by_language"]["en"]["hit_rate"] == 1.0
    assert r["by_language"]["fr"]["hit_rate"] == 0.0


def test_unreviewed_and_example_questions_are_refused(tmp_path):
    from pathlib import Path

    import eval.run_eval as run_eval
    with pytest.raises(InvalidQuestions, match="example row"):
        load_questions(Path(run_eval.__file__).with_name("questions.template.jsonl"))
    draft = tmp_path / "q.jsonl"
    draft.write_text(json.dumps(draft_row(hit("a.pdf", 1), "Q?")), encoding="utf-8")
    with pytest.raises(InvalidQuestions, match="reviewed"):
        load_questions(draft)


def test_latest_evaluation_is_exposed(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "EVAL_DIR", tmp_path)
    result = evaluate(
        [{"question": "q", "relevant": [{"source": "a.pdf"}]}], lambda q, k: [hit("a.pdf", 1)], 1
    )
    (tmp_path / "latest.json").write_text(json.dumps(result), encoding="utf-8")
    summary = m.latest_evaluation()
    assert set(summary) == {
        "run_at", "n_questions", "hit_rate", "precision_at_k", "recall_at_k", "mrr", "k"}
    (tmp_path / "latest.json").write_text("{broken", encoding="utf-8")
    assert m.latest_evaluation() is None


def test_draft_sampling_covers_documents():
    long = "x" * 300
    docs = [{"text": long, "metadata": {"source": "big.pdf", "page": i}} for i in range(50)]
    docs.append({"text": long, "metadata": {"source": "small.pdf", "page": 1}})
    picked = sample_chunks(docs, 4, seed=1)
    assert len(picked) == 4
    assert "small.pdf" in {d["metadata"]["source"] for d in picked}


def test_synthetic_questions_need_the_synthetic_flag(tmp_path):
    rows = tmp_path / "s.jsonl"
    rows.write_text(json.dumps({"question": "Q?", "synthetic": True, "reviewed": False,
                                "relevant": [{"source": "a.pdf", "page": 1}]}), encoding="utf-8")
    with pytest.raises(InvalidQuestions, match="synthetic"):
        load_questions(rows)                     # never mistaken for ground truth
    assert len(load_questions(rows, synthetic=True)) == 1

    reviewed = tmp_path / "r.jsonl"
    reviewed.write_text(json.dumps({"question": "Q?", "reviewed": True,
                                    "relevant": [{"source": "a.pdf"}]}), encoding="utf-8")
    with pytest.raises(InvalidQuestions, match="not synthetic"):
        load_questions(reviewed, synthetic=True)


def test_document_hit_ignores_the_page():
    s = score_question([hit("a.pdf", 9)], [{"source": "a.pdf", "page": 2}], k=1)
    assert s["hit_rate"] == 0.0 and s["doc_hit_rate"] == 1.0


def test_identical_text_from_two_files_takes_one_place():
    from core.retrieval.hybrid import collapse_duplicates, reciprocal_rank_fusion
    a = {"text": "Configure the  connector.", "metadata": {"source": "a.pdf", "page": 1}}
    a_fr = {"text": "configure the connector.", "metadata": {"source": "a_FR.pdf", "page": 1}}
    b = {"text": "Something else.", "metadata": {"source": "b.pdf", "page": 2}}
    ranked = collapse_duplicates(reciprocal_rank_fusion([[a, a_fr, b], [a_fr]]))
    assert [d["text"] for d in ranked] == ["configure the connector.", "Something else."]
    assert ranked[0]["metadata"]["source"] == "a_FR.pdf"     # ranked first by fusion
    assert ranked[0]["also_in"] == [{"source": "a.pdf", "page": 1}]
