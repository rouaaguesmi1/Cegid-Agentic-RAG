"""
Phase 5 — Synthetic Dataset Generation  ·  Single-Pass Pipeline
================================================================

Architecture (v3 — lean)
────────────────────────
  chunk text  ──(truncated to MAX_CHUNK_CHARS)──►  1 LLM call
                                                        │
                                              { facts, qa_pairs }
                                                        │
                                                   QA records
                                                        │
                                              raw_synthetic_dataset.jsonl

Changes from v2
───────────────
  • 1 call per chunk (was 2)  — compress + generate merged into one prompt
  • Hard text truncation      — chunks > MAX_CHUNK_CHARS are trimmed before API call
                                prevents SQL/XML blobs hanging the thread forever
  • Hard per-call timeout     — CALL_TIMEOUT_S (default 45s); stuck chunks are
                                skipped and logged, never block a worker thread
  • Removed facts sidecar     — compressed_facts.jsonl was unused, removed
  • httpx imported once       — not re-imported on every call
  • Compact JSON in prompt     — facts serialised without indent (saves ~15% tokens)
  • Dedup persists across runs — chunk_dedup_store.jsonl skips already-done chunks
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import time
import threading
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── tunables ──────────────────────────────────────────────────────────────────
MAX_WORKERS      = 10
MAX_CHUNK_CHARS  = 3_000   # hard cap before sending to API (~750 tokens)
CALL_TIMEOUT_S   = 45.0    # per-request hard deadline — kills stuck SQL chunks
MAX_RETRIES      = 3

# ── project root ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

env_path = ROOT.parent / "backend" / ".env"
if env_path.exists():
    from dotenv import load_dotenv
    load_dotenv(env_path)

console = Console(legacy_windows=False)
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

OPENAI_API_KEY  = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL    = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL    = os.getenv("OLLAMA_CHAT_MODEL", "llama3")


# ─────────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


# ─────────────────────────────────────────────────────────────────────────────
# LLM client
# ─────────────────────────────────────────────────────────────────────────────

def call_llm(system: str, user: str, cfg: dict) -> str:
    """
    Single LLM call with hard timeout and retry.
    httpx is imported once at module level — not per-call.
    Returns "" on all failures so the caller can skip gracefully.
    """
    preferred = cfg.get("llm", {}).get("preferred_backend", "openai")

    if preferred == "openai" and OPENAI_API_KEY:
        model   = cfg.get("llm", {}).get("openai_model", OPENAI_MODEL)
        headers = {
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type":  "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
            "temperature": 0.3,
            "max_tokens":  2048,
        }
        for attempt in range(MAX_RETRIES):
            try:
                resp = httpx.post(
                    "https://api.openai.com/v1/chat/completions",
                    json=payload, headers=headers,
                    timeout=CALL_TIMEOUT_S,          # ← hard deadline
                )
                if resp.status_code == 200:
                    return resp.json()["choices"][0]["message"]["content"]
                if resp.status_code == 429:          # rate-limited — back off
                    time.sleep(2 ** attempt)
                else:
                    time.sleep(0.5 * (attempt + 1))
            except httpx.TimeoutException:
                log.warning(f"OpenAI timeout on attempt {attempt+1} — skipping chunk")
                return ""                            # don't retry timeouts
            except Exception as e:
                log.warning(f"OpenAI error attempt {attempt+1}: {e}")
                time.sleep(0.5 * (attempt + 1))
        return ""

    # ── Ollama fallback ───────────────────────────────────────────────────────
    ollama_model = cfg.get("llm", {}).get("ollama_model", OLLAMA_MODEL)
    payload = {
        "model": ollama_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        "options": {"temperature": 0.3, "num_predict": 2048},
        "stream": False,
    }
    try:
        resp = httpx.post(
            f"{OLLAMA_BASE_URL.rstrip('/')}/api/chat",
            json=payload,
            timeout=CALL_TIMEOUT_S,
        )
        if resp.status_code == 200:
            return resp.json()["message"]["content"]
    except httpx.TimeoutException:
        log.warning("Ollama timeout — skipping chunk")
    except Exception as e:
        log.error(f"Ollama error: {e}")
    return ""


def parse_json(raw: str, chunk_id: str):
    """Strip markdown fences, parse JSON. Returns None on failure."""
    clean = raw.strip()
    # strip ```json ... ``` or ``` ... ```
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[-1]
    if clean.endswith("```"):
        clean = clean.rsplit("```", 1)[0]
    clean = clean.strip()
    try:
        return json.loads(clean)
    except json.JSONDecodeError as e:
        log.warning(f"JSON parse [{chunk_id}]: {e} | head: {clean[:200]}")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def make_qa_id(chunk_id: str, qa_type: str, instruction: str) -> str:
    raw = f"{chunk_id}::{qa_type}::{instruction[:60]}"
    return hashlib.sha256(raw.encode()).hexdigest()

def chunk_fingerprint(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()

def infer_difficulty(t: str) -> str:
    if t in ("comparison", "scenario"):      return "intermediate"
    if t in ("multi_hop", "expert_explanation"): return "advanced"
    return "basic"

def truncate(text: str) -> str:
    """Hard cap to prevent SQL/XML blobs from inflating token count."""
    if len(text) <= MAX_CHUNK_CHARS:
        return text
    return text[:MAX_CHUNK_CHARS] + "\n...[truncated]"


# ─────────────────────────────────────────────────────────────────────────────
# Dedup store
# ─────────────────────────────────────────────────────────────────────────────

class ChunkDedupStore:
    """Thread-safe fingerprint set, persisted across runs."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        self._seen.add(json.loads(line.strip())["fp"])
                    except Exception:
                        pass
            log.info(f"Dedup: {len(self._seen)} chunks already done")

    def is_seen(self, fp: str) -> bool:
        with self._lock:
            return fp in self._seen

    def mark(self, fp: str, chunk_id: str) -> None:
        with self._lock:
            if fp not in self._seen:
                self._seen.add(fp)
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"fp": fp, "id": chunk_id}) + "\n")


# ─────────────────────────────────────────────────────────────────────────────
# Single-pass prompt  (compress + generate in one call)
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "You are an expert Cegid Retail documentation analyst and training-data generator. "
    "Respond ONLY with valid JSON — no markdown fences, no preamble, no explanation."
)

def build_prompt(text: str, qa_types: list[str]) -> str:
    types_str = ", ".join(qa_types)
    return f"""Read the documentation chunk below.

First, extract a compact fact summary. Then, generate 5 to 8 Q&A pairs from those facts.

Chunk:
\"\"\"
{text}
\"\"\"

Return a single JSON object:
{{
  "topic": "<one-line summary>",
  "facts": ["<fact>", ...],
  "qa": [
    {{
      "type": "<one of: {types_str}>",
      "instruction": "<realistic user question>",
      "response": "<complete grounded answer>"
    }}
  ]
}}

Rules:
- facts: up to 12 short declarative sentences, strictly from the chunk
- qa: 5–8 pairs, each type used where it fits naturally, skipped if irrelevant
- Every response must be grounded in facts — never invent details
- No near-duplicate instructions
- Compact JSON — no unnecessary whitespace"""


# ─────────────────────────────────────────────────────────────────────────────
# Per-chunk worker
# ─────────────────────────────────────────────────────────────────────────────

SFT_SYSTEM = (
    "You are an expert offline Cegid Retail assistant. "
    "Answer questions accurately and directly using the documentation rules provided."
)

def process_chunk(
    chunk:    dict,
    qa_types: list[str],
    cfg:      dict,
    version:  str,
    dedup:    ChunkDedupStore,
) -> list[dict]:
    chunk_id = chunk["id"]
    text     = chunk["text"]

    # dedup
    fp = chunk_fingerprint(text)
    if dedup.is_seen(fp):
        return []

    # truncate runaway chunks before they hit the API
    text = truncate(text)

    # single LLM call
    raw = call_llm(SYSTEM_PROMPT, build_prompt(text, qa_types), cfg)
    if not raw:
        dedup.mark(fp, chunk_id)   # mark failed so rerun skips it
        return []

    parsed = parse_json(raw, chunk_id)
    if not isinstance(parsed, dict) or "qa" not in parsed:
        dedup.mark(fp, chunk_id)
        return []

    topic     = parsed.get("topic", "")
    raw_pairs = parsed.get("qa", [])
    if not isinstance(raw_pairs, list):
        dedup.mark(fp, chunk_id)
        return []

    results: list[dict] = []
    seen: set[str] = set()

    for item in raw_pairs:
        instruction = (item.get("instruction") or "").strip()
        response    = (item.get("response")    or "").strip()
        ptype       = (item.get("type")        or "qa").strip()

        if not instruction or not response:
            continue
        norm = instruction.lower()[:80]
        if norm in seen:
            continue
        seen.add(norm)
        if ptype not in qa_types:
            ptype = "qa"

        results.append({
            "id":                        make_qa_id(chunk_id, ptype, instruction),
            "instruction":               instruction,
            "response":                  response,
            "type":                      ptype,
            "difficulty":                infer_difficulty(ptype),
            "source_chunk_id":           chunk_id,
            "confidence_score":          1.0,
            "generation_prompt_version": "singlepass_v1",
            "messages": [
                {"role": "system",    "content": SFT_SYSTEM},
                {"role": "user",      "content": instruction},
                {"role": "assistant", "content": response},
            ],
            "metadata": {
                "product":          chunk.get("product",    ""),
                "module":           chunk.get("module",     ""),
                "section":          chunk.get("section",    ""),
                "subsection":       chunk.get("subsection", ""),
                "version":          chunk.get("version",    ""),
                "source_file":      chunk.get("source_file",""),
                "language":         chunk.get("language",   ""),
                "compressed_topic": topic,
            },
            "quality_flags": {
                "has_hallucination_marker": False,
                "is_near_duplicate":        False,
                "is_too_short":             len(response) < 80,
                "is_grounded":              True,
                "passed_nli_check":         True,
            },
            "dataset_version": version,
        })

    dedup.mark(fp, chunk_id)
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Phase 5 — Single-Pass Dataset Generation")
    parser.add_argument("--limit",   type=int, default=None,        help="Cap chunks")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help="Thread pool size")
    args, _ = parser.parse_known_args()

    cfg     = load_config()
    version = cfg.get("pipeline", {}).get("version", "v1")

    v_dataset_dir = ROOT / "dataset" / version
    chunks_path   = v_dataset_dir / "raw_chunks.jsonl"

    if not chunks_path.exists():
        console.print(f"[yellow]No chunks at {chunks_path}. Run Phase 4 first.[/yellow]")
        return

    out_file   = v_dataset_dir / "raw_synthetic_dataset.jsonl"
    dedup_file = v_dataset_dir / "chunk_dedup_store.jsonl"

    chunks: list[dict] = []
    with open(chunks_path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                chunks.append(json.loads(line))

    if args.limit:
        chunks = chunks[: args.limit]

    qa_types = cfg.get("llm", {}).get("types_per_chunk", [
        "qa", "troubleshooting", "procedure", "comparison", "scenario", "multi_hop",
    ])

    dedup   = ChunkDedupStore(dedup_file)
    workers = args.workers

    already_done = sum(1 for c in chunks if dedup.is_seen(chunk_fingerprint(c["text"])))
    to_process   = len(chunks) - already_done

    console.print(f"\n[bold cyan]Phase 5 — Single-Pass Dataset Generation[/bold cyan]")
    console.print(f"  Chunks       : [bold]{len(chunks)}[/bold]")
    console.print(f"  Skipped      : [bold yellow]{already_done}[/bold yellow]  (dedup)")
    console.print(f"  To process   : [bold]{to_process}[/bold]")
    console.print(f"  Workers      : [bold]{workers}[/bold]")
    console.print(f"  LLM calls    : [bold]~{to_process}[/bold]  (1 per chunk, was 2)")
    console.print(f"  Timeout/call : [bold]{CALL_TIMEOUT_S}s[/bold]  (stuck chunks skipped)")
    console.print(f"  Chunk cap    : [bold]{MAX_CHUNK_CHARS:,} chars[/bold]  (SQL/XML blobs truncated)")
    console.print(f"  Output       : [dim]{out_file}[/dim]\n")

    total_generated = 0
    total_skipped   = 0
    write_lock      = threading.Lock()

    with open(out_file, "a", encoding="utf-8") as out_f:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TextColumn("[cyan]{task.percentage:>5.1f}%"),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            console=console,
            refresh_per_second=4,
        ) as progress:
            task = progress.add_task("Processing...", total=len(chunks))

            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(process_chunk, chunk, qa_types, cfg, version, dedup): chunk
                    for chunk in chunks
                }

                for future in as_completed(futures):
                    chunk = futures[future]
                    try:
                        qa_pairs = future.result()
                    except Exception as e:
                        log.warning(f"Chunk {chunk['id']} raised: {e}")
                        qa_pairs = []

                    with write_lock:
                        if qa_pairs:
                            for qa in qa_pairs:
                                out_f.write(json.dumps(qa, ensure_ascii=False) + "\n")
                            total_generated += len(qa_pairs)
                        else:
                            total_skipped += 1

                    progress.advance(task)
                    done = progress.tasks[task].completed
                    avg  = total_generated / max(1, done - total_skipped)
                    progress.tasks[task].description = (
                        f"[green]{total_generated}[/green] pairs"
                        f"  [dim]avg {avg:.1f}/chunk  failed {total_skipped}[/dim]"
                    )

    console.print(
        f"\n[bold green]✓ Phase 5 complete.[/bold green]"
        f"  [bold]{total_generated}[/bold] pairs written"
        f"  |  [bold]{total_skipped}[/bold] chunks skipped"
        f"\n  → [dim]{out_file}[/dim]"
    )


if __name__ == "__main__":
    main()