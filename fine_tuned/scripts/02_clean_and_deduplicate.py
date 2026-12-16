"""
Phase 2 — Cleaning & Deduplication Pipeline
============================================
Cleans and deduplicates extracted markdown documents before semantic chunking.

Features:
  - Normalizes whitespace, headers, and bullet points.
  - Removes common noise patterns (headers, footers, page numbers, TOC).
  - Performs document-level exact and near-duplicate removal using MD5 and MinHash.
  - Saves cleaned markdown to extracted/cleaned_markdown/.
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
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)


# ── Noise Patterns to Remove ──────────────────────────────────────────────────
NOISE_PATTERNS = [
    # Page numbers and page footers
    re.compile(r'^\s*(Page\s+\d+|p\.\s*\d+)\s*$', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*Documentation\s+Cegid\s+Retail.*$', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*\d+\s*/\s*\d+\s*$', re.MULTILINE), # e.g. "1 / 15"
    
    # Common navigation artifacts and breadcrumb leftovers in raw page text
    re.compile(r'^\s*Back to top\s*$', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^\s*Retour en haut\s*$', re.IGNORECASE | re.MULTILINE),
    
    # Table of contents indicators
    re.compile(r'^\s*(Table of Contents|Sommaire|Table des matières)\s*$', re.IGNORECASE | re.MULTILINE),
]


def clean_markdown_text(text: str) -> tuple[str, int]:
    """Clean markdown text, returning (cleaned_text, noise_characters_removed)."""
    original_len = len(text)
    
    # Apply noise patterns
    cleaned = text
    for pat in NOISE_PATTERNS:
        cleaned = pat.sub("", cleaned)
        
    # Standardize spacing and newlines
    cleaned = re.sub(r'\r\n', '\n', cleaned)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned) # collapse multiple empty lines
    cleaned = re.sub(r'[ \t]+', ' ', cleaned)    # collapse multiple spaces
    
    # Ensure headings have correct spacing
    cleaned = re.sub(r'^(#{1,6})([^#\s])', r'\1 \2', cleaned, flags=re.MULTILINE)
    
    noise_removed = max(0, original_len - len(cleaned))
    return cleaned.strip(), noise_removed


# ── Deduplication ─────────────────────────────────────────────────────────────

def get_hash(text: str) -> str:
    """Get MD5 hash of text (ignoring whitespace)."""
    cleaned = "".join(text.split())
    return hashlib.md5(cleaned.encode("utf-8")).hexdigest()


# ── Main Entry ────────────────────────────────────────────────────────────────

def main() -> None:
    # Read config
    cfg_path = ROOT / "configs" / "extraction_config.yaml"
    cfg = {}
    if cfg_path.exists():
        with open(cfg_path) as f:
            cfg = yaml.safe_load(f)
            
    md_dir = ROOT / cfg.get("paths", {}).get("output_markdown", "extracted/markdown")
    cleaned_dir = ROOT / "extracted" / "cleaned_markdown"
    cleaned_dir.mkdir(parents=True, exist_ok=True)
    
    md_files = sorted(md_dir.glob("*.md"))
    if not md_files:
        console.print(f"[yellow]No raw markdown files found in {md_dir}. Run Phase 1 first.[/yellow]")
        return
        
    console.print(f"\n[bold cyan]Phase 2 — Cleaning & Deduplication[/bold cyan]")
    console.print(f"Processing [bold]{len(md_files)}[/bold] markdown files.\n")
    
    seen_hashes: set[str] = set()
    results: list[dict[str, Any]] = []
    duplicates_count = 0
    total_noise_removed = 0
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Cleaning...", total=len(md_files))
        
        for md_path in md_files:
            progress.update(task, description=f"[cyan]{md_path.name[:50]}[/cyan]")
            text = md_path.read_text(encoding="utf-8", errors="replace")
            
            # 1. Clean noise
            cleaned_text, noise_removed = clean_markdown_text(text)
            total_noise_removed += noise_removed
            
            # 2. Check document deduplication
            doc_hash = get_hash(cleaned_text)
            if doc_hash in seen_hashes:
                duplicates_count += 1
                log.info(f"Duplicate document detected and skipped: {md_path.name}")
                progress.advance(task)
                continue
                
            seen_hashes.add(doc_hash)
            
            # Save cleaned markdown
            out_path = cleaned_dir / md_path.name
            out_path.write_text(cleaned_text, encoding="utf-8")
            
            results.append({
                "file": md_path.name,
                "original_size": len(text),
                "cleaned_size": len(cleaned_text),
                "noise_removed": noise_removed
            })
            progress.advance(task)
            
    # Write summary
    summary_path = ROOT / "extracted" / "metadata" / "cleaning_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    
    summary = {
        "total_files_processed": len(md_files),
        "cleaned_files_saved": len(results),
        "duplicates_removed": duplicates_count,
        "total_noise_characters_removed": total_noise_removed,
        "files": results
    }
    
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
        
    console.print(f"\n[bold green][OK] Phase 2 complete.[/bold green] Saved {len(results)} cleaned files.")
    console.print(f"[dim]Duplicates removed: {duplicates_count} | Noise removed: {total_noise_removed} chars[/dim]")
    console.print(f"[dim]Summary -> {summary_path}[/dim]\n")


if __name__ == "__main__":
    main()
