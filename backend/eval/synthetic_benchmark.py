"""
Generate a SYNTHETIC retrieval benchmark, to compare indexes before humans have
reviewed real questions.

    python eval/synthetic_benchmark.py --count 80 --output data/eval/synthetic.jsonl
    python eval/run_eval.py data/eval/synthetic.jsonl --synthetic --collection documents
    python eval/run_eval.py data/eval/synthetic.jsonl --synthetic --collection documents_v2

Questions are written by the LLM from random pages of the original PDFs (not from
either index's chunks), so neither index is favoured. They are machine-made:
useful to compare two indexes with each other, not as a measure of real quality.
run_eval.py only accepts them with --synthetic and never shows them on the dashboard.

This sends page excerpts to the configured LLM provider (paid with OpenAI, about
a cent for 100 questions with gpt-4o-mini).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

MIN_CHARS = 400
MAX_CHARS = 3500

PROMPT = """You write test questions for a search engine over software documentation.

Below is one page of the document "{source}". Write ONE question that:
- a user of this software could realistically ask,
- is answered by a specific fact or procedure on this page,
- uses your own words: do not copy any phrase of more than three words from the page,
  and avoid its rare identifiers unless the user would know them,
- is in {language}.
If the page has no such fact (table of contents, index, cover, legal notice, blank),
set "usable" to false.

Reply with JSON only: {{"usable": true, "question": "..."}}

PAGE {page}:
\"\"\"
{text}
\"\"\""""


def sample_pages(files: list[Path], count: int, seed: int) -> list[tuple[Path, int, str]]:
    """Round-robin over documents, a random text page each time, without repeats."""
    import fitz

    rng = random.Random(seed)
    pages: dict[Path, list[tuple[int, str]]] = {}
    for f in files:
        with fitz.open(str(f)) as doc:
            usable = [(n, page.get_text()) for n, page in enumerate(doc, start=1)]
        usable = [(n, t) for n, t in usable if len(t.strip()) >= MIN_CHARS]
        if usable:
            rng.shuffle(usable)
            pages[f] = usable
    order = list(pages)
    rng.shuffle(order)
    picked = []
    while len(picked) < count and any(pages.values()):
        for f in order:
            if pages[f] and len(picked) < count:
                n, text = pages[f].pop()
                picked.append((f, n, text))
    return picked


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--count", type=int, default=80)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--collections", default="documents,documents_v2",
                    help="only documents present in all of these collections")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    import config
    from core.generate.generator import generate_agent_step
    from core.language.translator import detect_language
    from infra.vector_store import list_sources

    common = None
    for name in filter(None, args.collections.split(",")):
        names = {s["name"] for s in list_sources(name)}
        common = names if common is None else common & names
    files = sorted(f for f in config.UPLOAD_DIR.glob("*.pdf") if common is None or f.name in common)
    if not files:
        print("No document is present in all the collections.", file=sys.stderr)
        return 2

    rows, skipped = [], 0
    for f, page, text in sample_pages(files, args.count, args.seed):
        lang = detect_language(text)
        raw = generate_agent_step(
            "You write evaluation questions. Reply with JSON only.",
            PROMPT.format(source=f.stem, language="French" if lang == "fr" else "English",
                          page=page, text=text[:MAX_CHARS]),
            json_mode=True, max_tokens=200,
        )
        try:
            item = json.loads(raw)
        except ValueError:
            item = {}
        if not item.get("usable") or not str(item.get("question", "")).strip():
            skipped += 1
            continue
        rows.append({"question": item["question"].strip(), "language": lang,
                     "relevant": [{"source": f.name, "page": page}],
                     "synthetic": True, "reviewed": False})
        print(f"{len(rows):>3} [{lang}] {f.name} p.{page}: {item['question'].strip()}", flush=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                           encoding="utf-8")
    print(f"\n{len(rows)} questions written to {args.output} ({skipped} pages skipped)")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
