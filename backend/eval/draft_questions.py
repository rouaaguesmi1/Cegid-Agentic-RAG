"""
Draft evaluation questions from random indexed chunks, for a human to review.

    python eval/draft_questions.py --count 40            # you write the questions
    python eval/draft_questions.py --count 40 --use-llm  # the LLM suggests them

Every row is written with "reviewed": false and run_eval.py refuses such rows.
For each one: check that the question is what a real user would ask, add any
other page that also answers it, then set "reviewed" to true. Questions drafted
from a chunk reuse its wording, which makes retrieval look better than it is, so
rephrase them and add real user questions as well.

--use-llm sends the excerpts to the configured LLM provider, which is paid with OpenAI.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

MIN_CHARS = 250


def sample_chunks(docs: list[dict], count: int, seed: int) -> list[dict]:
    """Pick chunks round-robin over documents so large files do not dominate."""
    rng = random.Random(seed)
    by_source: dict[str, list[dict]] = {}
    for d in docs:
        source = (d.get("metadata") or {}).get("source")
        if source and len(d["text"]) >= MIN_CHARS:
            by_source.setdefault(source, []).append(d)
    groups = list(by_source.values())
    rng.shuffle(groups)
    for group in groups:
        rng.shuffle(group)
    picked: list[dict] = []
    while groups and len(picked) < count:
        for group in groups:
            picked.append(group.pop())
            if len(picked) == count:
                break
        groups = [g for g in groups if g]
    return picked


def draft_row(doc: dict, question: str = "") -> dict:
    meta = doc["metadata"]
    return {
        "reviewed": False,
        "question": question,
        "language": meta.get("language", ""),
        "relevant": [{"source": meta["source"], "page": meta.get("page")}],
        "excerpt": doc["text"][:600],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Draft evaluation questions for human review."
    )
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--use-llm", action="store_true", help="suggest questions (API cost)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    import config
    from infra.vector_store import get_all_documents

    output = args.output or config.DATA_DIR / "eval" / "questions_draft.jsonl"
    if output.exists():
        print(f"{output} already exists; move it or choose --output.", file=sys.stderr)
        return 2
    output.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    for doc in sample_chunks(get_all_documents(), args.count, args.seed):
        question = ""
        if args.use_llm:
            from core.generate.generator import generate_agent_step
            language = "French" if doc["metadata"].get("language") == "fr" else "English"
            question = generate_agent_step(
                "You write search questions for a documentation assistant. "
                "Return only the question.",
                f"Write one question in {language} that a user would ask and that this "
                "excerpt answers. Do not copy its wording or mention the excerpt.\n\n"
                f"{doc['text']}",
            ).strip()
        rows.append(draft_row(doc, question))

    with open(output, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} drafts written to {output}. Review them before running run_eval.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
