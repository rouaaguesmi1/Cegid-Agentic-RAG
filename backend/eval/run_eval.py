"""
Offline retrieval evaluation against human-reviewed questions.

    python eval/run_eval.py questions.jsonl                          # current index
    python eval/run_eval.py questions.jsonl --collection documents_v2

Each line of the input file:

    {"question": "...", "language": "fr", "reviewed": true,
     "relevant": [{"source": "Guide.pdf", "page": 12}]}

`page` is optional; without it any chunk of the document counts as relevant.
Lines must have "reviewed": true, so drafts cannot be mistaken for ground truth.

Running this embeds every question with the configured provider. With OpenAI that
is a paid API call, although a very small one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class InvalidQuestions(ValueError):
    """The question file cannot be used as ground truth."""


def load_questions(path: Path, synthetic: bool = False) -> list[dict]:
    """Read and validate the question file, reporting every bad line at once."""
    questions, problems = [], []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as e:
            problems.append(f"line {n}: invalid JSON ({e})")
            continue
        relevant = item.get("relevant")
        if item.get("example"):
            problems.append(f"line {n}: is an example row, delete it")
        elif bool(item.get("synthetic")) != synthetic:
            problems.append(f"line {n}: " + ("is not synthetic" if synthetic else
                            "is synthetic: run with --synthetic, it is not ground truth"))
        elif not synthetic and item.get("reviewed") is not True:
            problems.append(f'line {n}: needs "reviewed": true after a human checks it')
        elif not str(item.get("question", "")).strip():
            problems.append(f"line {n}: question is empty")
        elif not relevant or not all(r.get("source") for r in relevant):
            problems.append(f"line {n}: needs at least one relevant source")
        else:
            questions.append(item)
    if problems:
        raise InvalidQuestions("\n".join(problems))
    if not questions:
        raise InvalidQuestions("the file contains no questions")
    return questions


def _matches(hit: dict, target: dict) -> bool:
    meta = hit.get("metadata") or {}
    if meta.get("source") != target["source"]:
        return False
    return target.get("page") is None or str(meta.get("page")) == str(target["page"])


def score_question(hits: list[dict], relevant: list[dict], k: int) -> dict:
    """
    Metrics for one question.

    Precision counts relevant chunks in the top k. Recall counts distinct relevant
    entries that were found, so several chunks of one page cannot push it above 1.
    """
    from observability.metrics import mean_reciprocal_rank, precision_at_k

    top = hits[:k]
    flags = [any(_matches(h, r) for r in relevant) for h in top]
    sources = {r["source"] for r in relevant}
    found = sum(any(_matches(h, r) for h in top) for r in relevant)
    return {
        "hit_rate": float(any(flags)),
        "precision_at_k": precision_at_k(flags, k),
        "recall_at_k": found / len(relevant),
        "mrr": mean_reciprocal_rank(flags),
        # The right document anywhere in the top k, whatever the page.
        "doc_hit_rate": float(any((h.get("metadata") or {}).get("source") in sources for h in top)),
    }


def _mean(rows: list[dict]) -> dict:
    return {
        key: round(sum(r[key] for r in rows) / len(rows), 4)
        for key in ("hit_rate", "precision_at_k", "recall_at_k", "mrr", "doc_hit_rate")
    }


def evaluate(questions: list[dict], retrieve: Callable[[str, int], list[dict]], k: int) -> dict:
    """Run every question through `retrieve(question, k)` and average the metrics."""
    details, by_language = [], defaultdict(list)
    for item in questions:
        hits = retrieve(item["question"], k)
        scores = score_question(hits, item["relevant"], k)
        by_language[item.get("language") or "unknown"].append(scores)
        details.append({
            "question": item["question"],
            "relevant": item["relevant"],
            "retrieved": [
                {key: (h.get("metadata") or {}).get(key) for key in ("source", "page")}
                for h in hits[:k]
            ],
            **scores,
        })
    return {
        "run_at": datetime.now(UTC).isoformat(),
        "n_questions": len(questions),
        "k": k,
        **_mean(details),
        "by_language": {
            lang: {"n_questions": len(rows), **_mean(rows)}
            for lang, rows in sorted(by_language.items())
        },
        "questions": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate retrieval against reviewed questions."
    )
    parser.add_argument("questions", type=Path)
    parser.add_argument("--k", type=int, help="results per question (default: TOP_K_FINAL)")
    parser.add_argument("--collection", help="Chroma collection to evaluate")
    parser.add_argument(
        "--no-latest", action="store_true",
        help="do not update latest.json, which the dashboard shows",
    )
    parser.add_argument(
        "--synthetic", action="store_true",
        help="questions from synthetic_benchmark.py: to compare indexes; never shown on the dashboard",
    )
    args = parser.parse_args()

    # Modules bind COLLECTION_NAME on import, so it has to be set before them.
    if args.collection:
        os.environ["COLLECTION_NAME"] = args.collection
    import config

    try:
        questions = load_questions(args.questions, synthetic=args.synthetic)
    except (InvalidQuestions, OSError) as e:
        print(f"Cannot use {args.questions}:\n{e}", file=sys.stderr)
        return 2

    from core.retrieval.bm25 import build_index
    from core.retrieval.hybrid import hybrid_retrieve
    from infra.vector_store import collection_stats

    if not collection_stats()["total_chunks"]:
        print(f"Collection '{config.COLLECTION_NAME}' is empty.", file=sys.stderr)
        return 2
    build_index()

    k = args.k or config.TOP_K_FINAL
    result = evaluate(questions, lambda q, n: hybrid_retrieve(q, top_k=n), k)
    result["collection"] = config.COLLECTION_NAME
    result["synthetic"] = args.synthetic

    out_dir = config.DATA_DIR / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    kind = "synthetic_" if args.synthetic else ""
    report = out_dir / f"{stamp}_{kind}{config.COLLECTION_NAME}.json"
    report.write_text(payload, encoding="utf-8")
    if not (args.no_latest or args.synthetic):
        (out_dir / "latest.json").write_text(payload, encoding="utf-8")

    print(f"Collection {config.COLLECTION_NAME}, k={k}")
    if args.synthetic:
        print("SYNTHETIC questions: compare indexes with this, do not report it as quality.")
    print(f"{'':10}{'n':>5}{'hit rate':>10}{'P@k':>8}{'R@k':>8}{'MRR':>8}{'doc hit':>9}")
    for name, row in [("all", result), *result["by_language"].items()]:
        print(f"{name:10}{row['n_questions']:>5}{row['hit_rate']:>10.2f}"
              f"{row['precision_at_k']:>8.2f}{row['recall_at_k']:>8.2f}{row['mrr']:>8.2f}"
              f"{row['doc_hit_rate']:>9.2f}")
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
