"""
Export positively rated answers as instruction-tuning examples.

Usage (from backend/):  python -m core.generate.finetuning --output dataset.jsonl

Only answers rated "up" that have both a response and retrieved context are
exported. The context is the excerpt shown in the UI when the user gave the
rating, so it can be shorter than what the model saw. Review the file before
training on it: it contains user questions and document content.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import config

INSTRUCTION = (
    "You are a helpful RAG assistant. Answer the question based on the provided context."
)


def generate_finetuning_dataset(output_file: str | Path = "finetuning_dataset.jsonl") -> int:
    """Write the dataset and return the number of examples. Relative paths go to DATA_DIR."""
    from infra.db import db

    with db._get_connection() as conn:
        rows = conn.execute(
            "SELECT query, response, chunks FROM feedback WHERE rating = 'up' ORDER BY ts"
        ).fetchall()

    examples: dict[tuple[str, str], dict] = {}
    for row in rows:
        try:
            chunks = json.loads(row["chunks"] or "[]")
        except ValueError:
            continue
        context = "\n---\n".join(
            f"[{c.get('source', '?')}, p.{c.get('page', '?')}]\n{c['text']}"
            for c in chunks if isinstance(c, dict) and c.get("text")
        )
        query, response = row["query"].strip(), row["response"].strip()
        if not (context and query and response):
            continue
        examples[(query, response)] = {
            "instruction": INSTRUCTION,
            "input": f"Context:\n{context}\n\nQuestion: {query}",
            "output": response,
        }

    with open(config.DATA_DIR / output_file, "w", encoding="utf-8") as f:
        for item in examples.values():
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return len(examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export rated answers as training examples.")
    parser.add_argument("--output", default="finetuning_dataset.jsonl")
    args = parser.parse_args()
    count = generate_finetuning_dataset(args.output)
    print(f"Exported {count} examples to {config.DATA_DIR / args.output}")
