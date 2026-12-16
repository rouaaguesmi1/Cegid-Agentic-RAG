"""
Phase 6 — Dataset Quality Control & Validation
==============================================
Loads, validates against qa_schema.json, filters, deduplicates,
and generates versioned dataset splits (train/val/test).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from rich.console import Console
from rich.table import Table

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from splitting import source_document, split_by_document  # noqa: E402

console = Console(legacy_windows=False)
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


# ── Thresholds & Constants ────────────────────────────────────────────────────

MIN_INSTRUCTION_LEN = 15
MIN_OUTPUT_LEN      = 30
MAX_OUTPUT_LEN      = 4000
MINHASH_THRESHOLD   = 0.85
TRAIN_SPLIT         = 0.85
VAL_SPLIT           = 0.10

HALLUCINATION_MARKERS = [
    "as an AI", "as a language model", "I cannot", "I don't have access",
    "je suis une IA", "en tant qu'IA", "je ne peux pas", "fabricated", "made up",
]

# ── Normalization Maps ────────────────────────────────────────────────────────
# Maps non-schema values produced by older/alternative prompt templates
# to their canonical schema equivalents.

TYPE_ALIASES: dict[str, str] = {
    "direct_qa":      "qa",
    "scenario_based": "scenario",
    "procedural":     "procedure",
}

VERSION_ALIASES: dict[str, str] = {
    "hierarchical_v1": "1.0.0",
    "singlepass_v1":   "1.1.0",  
}


# ── Config ────────────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    return {}


# ── Normalization ─────────────────────────────────────────────────────────────

def normalize_qa_pair(pair_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Return a copy of pair_dict with known alias values replaced by their
    canonical schema equivalents.

    Fields normalised:
      - type                    : e.g. 'direct_qa'      -> 'qa'
      - generation_prompt_version: e.g. 'hierarchical_v1' -> '1.0.0'
    """
    normalized = pair_dict.copy()

    original_type = normalized.get("type", "")
    canonical_type = TYPE_ALIASES.get(original_type, original_type)
    if canonical_type != original_type:
        log.debug("Normalized type: '%s' -> '%s'  (id=%s)", original_type, canonical_type, normalized.get("id", "?"))
    normalized["type"] = canonical_type

    original_ver = normalized.get("generation_prompt_version", "")
    canonical_ver = VERSION_ALIASES.get(original_ver, original_ver)
    if canonical_ver != original_ver:
        log.debug("Normalized version: '%s' -> '%s'  (id=%s)", original_ver, canonical_ver, normalized.get("id", "?"))
    normalized["generation_prompt_version"] = canonical_ver

    return normalized


# ── Schema Validation ─────────────────────────────────────────────────────────

_QA_SCHEMA: dict | None = None

REQUIRED_KEYS = [
    "id", "instruction", "response", "type", "difficulty",
    "source_chunk_id", "confidence_score", "generation_prompt_version",
]


def _load_schema() -> dict | None:
    global _QA_SCHEMA
    if _QA_SCHEMA is not None:
        return _QA_SCHEMA
    schema_path = ROOT / "schemas" / "qa_schema.json"
    if schema_path.exists():
        with open(schema_path, "r", encoding="utf-8") as f:
            _QA_SCHEMA = json.load(f)
        return _QA_SCHEMA
    log.warning("qa_schema.json not found — skipping JSON-Schema validation.")
    return None


def validate_qa_pair(pair_dict: dict[str, Any]) -> bool:
    """
    Validate a QA pair against qa_schema.json.

    Normalisation is applied to a copy before validation so that records
    produced by older prompt templates (e.g. hierarchical_v1) are accepted
    and their canonical values written back into the original dict.

    Returns True if the record is valid (after normalisation), False otherwise.
    """
    # Normalise first — works on a copy so the original is only mutated on success
    normalized = normalize_qa_pair(pair_dict)

    schema = _load_schema()

    if schema is not None:
        try:
            from jsonschema import validate
            validate(instance=normalized, schema=schema)
            # Validation passed — write canonical values back to the source record
            pair_dict["type"] = normalized["type"]
            pair_dict["generation_prompt_version"] = normalized["generation_prompt_version"]
            return True
        except ImportError:
            log.warning("jsonschema not installed — falling back to key-presence check.")
            # Fall through to manual check below
        except Exception as e:
            log.warning("QA Schema validation failed: %s", e)
            return False

    # Fallback: manual required-key check
    if not all(k in normalized for k in REQUIRED_KEYS):
        return False

    # Write back even on fallback path
    pair_dict["type"] = normalized["type"]
    pair_dict["generation_prompt_version"] = normalized["generation_prompt_version"]
    return True


# ── Noise & Hallucination Checks ──────────────────────────────────────────────

def is_noisy_instruction(text: str) -> bool:
    if len(text) < MIN_INSTRUCTION_LEN:
        return True
    if re.search(r'(\b\w\b\s*){10,}', text):
        return True
    return False

def is_noisy_response(text: str) -> bool:
    if len(text) < MIN_OUTPUT_LEN:      
        return True
    if re.search(r'(\b\w\b\s*){10,}', text):
        return True
    return False


def is_too_long(text: str) -> bool:
    return len(text) > MAX_OUTPUT_LEN


def has_hallucination(text: str) -> bool:
    text_lower = text.lower()
    return any(m.lower() in text_lower for m in HALLUCINATION_MARKERS)


# ── Deduplication ─────────────────────────────────────────────────────────────

def deduplicate_records(records: list[dict], threshold: float = MINHASH_THRESHOLD) -> list[dict]:
    """
    Exact deduplication on normalised instruction text via MD5 hash.

    The threshold parameter is kept for API compatibility with future
    MinHash-based fuzzy deduplication.
    """
    seen_hashes: set[str] = set()
    unique: list[dict] = []
    duplicates = 0

    for r in records:
        text = "".join(r["instruction"].lower().split())
        h = hashlib.md5(text.encode("utf-8")).hexdigest()
        if h in seen_hashes:
            duplicates += 1
            r.setdefault("quality_flags", {})["is_near_duplicate"] = True
            continue
        seen_hashes.add(h)
        unique.append(r)

    console.print(f"  Removed [yellow]{duplicates}[/yellow] duplicate QA pairs.")
    return unique


# ── JSONL helpers ─────────────────────────────────────────────────────────────

def read_jsonl(path: Path) -> list[dict]:
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as e:
                    log.warning("Skipping malformed JSON line: %s", e)
    return records


def write_jsonl(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ── Main Entry ────────────────────────────────────────────────────────────────

def main() -> None:
    cfg     = load_config()
    version = cfg.get("pipeline", {}).get("version", "v1")

    v_dataset_dir = ROOT / "dataset" / version
    raw_synthetic = v_dataset_dir / "raw_synthetic_dataset.jsonl"

    if not raw_synthetic.exists():
        console.print(
            f"[yellow]No synthetic dataset found at {raw_synthetic}. "
            "Run Phase 5 first.[/yellow]"
        )
        return

    console.print(f"\n[bold cyan]Phase 6 — Quality Control & Split[/bold cyan]")
    console.print(f"Validating dataset [bold]{version}[/bold]\n")

    all_records = read_jsonl(raw_synthetic)
    console.print(f"Loaded [bold]{len(all_records)}[/bold] raw records.")

    # ── 1. Quality Filtering ──────────────────────────────────────────────────
    filtered: list[dict] = []
    rejection_reasons: dict[str, int] = {
        "noisy_instruction": 0,
        "noisy_response":    0,
        "response_too_long": 0,
        "hallucination":     0,
        "schema_invalid":    0,
    }

    for r in all_records:
        flags = r.setdefault("quality_flags", {})

        if is_noisy_instruction(r.get("instruction", "")):
            flags["is_too_short"]  = True
            flags["is_grounded"]   = False
            rejection_reasons["noisy_instruction"] += 1
            continue

        if is_noisy_response(r.get("response", "")):
            flags["is_too_short"]  = True
            flags["is_grounded"]   = False
            rejection_reasons["noisy_response"] += 1
            continue

        if is_too_long(r.get("response", "")):
            flags["is_too_long"] = True
            rejection_reasons["response_too_long"] += 1
            continue

        if has_hallucination(r.get("response", "")):
            flags["has_hallucination_marker"] = True
            flags["passed_nli_check"]         = False
            rejection_reasons["hallucination"] += 1
            continue

        if not validate_qa_pair(r):
            rejection_reasons["schema_invalid"] += 1
            continue

        filtered.append(r)

    total_rejected = sum(rejection_reasons.values())
    console.print(f"  Validity check: filtered out [yellow]{total_rejected}[/yellow] records.")

    # Print rejection breakdown
    rej_tbl = Table(title="Rejection Breakdown", show_lines=True)
    rej_tbl.add_column("Reason",  style="red")
    rej_tbl.add_column("Count",   justify="right")
    for reason, count in rejection_reasons.items():
        if count:
            rej_tbl.add_row(reason.replace("_", " ").title(), str(count))
    console.print(rej_tbl)

    # ── 2. Deduplication ──────────────────────────────────────────────────────
    cleaned = deduplicate_records(filtered, MINHASH_THRESHOLD)

    write_jsonl(cleaned, v_dataset_dir / "clean_dataset.jsonl")
    console.print(f"  Clean dataset written: [bold]{len(cleaned)}[/bold] records.")

    # ── 3. Split by source document (no document is shared between splits) ────
    train, val, test = split_by_document(cleaned, TRAIN_SPLIT, VAL_SPLIT)

    splits = {
        "train":      (train, v_dataset_dir / "train"      / "train.jsonl"),
        "validation": (val,   v_dataset_dir / "validation" / "validation.jsonl"),
        "test":       (test,  v_dataset_dir / "test"       / "test.jsonl"),
    }

    for _, (recs, path) in splits.items():
        write_jsonl(recs, path)

    # ── Summary Table ─────────────────────────────────────────────────────────
    total = len(cleaned)
    tbl = Table(title="Dataset Splitting Summary", show_lines=True)
    tbl.add_column("Split",      style="cyan")
    tbl.add_column("Records",    justify="right")
    tbl.add_column("Percentage", justify="right")
    tbl.add_column("Documents",  justify="right")
    for name, (recs, _) in splits.items():
        pct = f"{100 * len(recs) / max(total, 1):.1f}%"
        tbl.add_row(name.capitalize(), str(len(recs)), pct,
                    str(len({source_document(r) for r in recs})))
    console.print(tbl)

    console.print(
        f"\n[bold green][OK] Phase 6 complete.[/bold green] "
        "Versioned splits created successfully.\n"
    )


if __name__ == "__main__":
    main()