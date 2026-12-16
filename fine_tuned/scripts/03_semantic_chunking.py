"""
Phase 3 — Restructured Semantic Chunking & Integrated Image Understanding
========================================================================
Reads cleaned documents/markdown and page metadata to chunk text,
resolves associated images/tables, runs VLM/OCR analysis on-the-fly,
and outputs chunk objects conforming to schemas/chunk_schema.json.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator

import yaml
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


# ── Config Loader ────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "extraction_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


# ── Tokenizer (fast, offline) ─────────────────────────────────────────────────

def count_tokens(text: str) -> int:
    """Counts tokens using approximate fallback to avoid network calls."""
    return max(1, len(text) // 4)


# ── VLM / OCR Image Analyzer ─────────────────────────────────────────────────

def run_ocr(image_path: Path) -> str:
    """Fallback OCR extraction via pytesseract."""
    try:
        import pytesseract
        from PIL import Image
        img = Image.open(image_path)
        return pytesseract.image_to_string(img, lang="fra+eng").strip()
    except Exception as e:
        log.warning(f"OCR failed for {image_path.name}: {e}")
        return ""


def analyze_image_with_vlm(image_path: Path, cfg: dict) -> dict[str, Any]:
    """Runs VLM analysis on the image. Falls back to OCR if VLM is unavailable."""
    analysis = {
        "image_path": str(image_path.relative_to(ROOT)).replace("\\", "/"),
        "ocr_text": "",
        "description": "Image showing Cegid Retail documentation content.",
        "semantic_role": "screenshot",
        "ui_elements": [],
        "workflow_steps": []
    }
    
    vlm_cfg = cfg.get("image_analysis", {})
    if not vlm_cfg.get("enabled", True):
        return analysis

    # Extract OCR text first
    ocr_text = run_ocr(image_path)
    analysis["ocr_text"] = ocr_text

    # Attempt Ollama VLM (LLaVA / Qwen2-VL)
    try:
        import httpx
        with open(image_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode("utf-8")
            
        ollama_url = vlm_cfg.get("ollama_url", "http://localhost:11434/api/generate")
        model = vlm_cfg.get("fallback_model", "llava")
        
        prompt = (
            "Analyze this image from Cegid Retail documentation. "
            "Return a JSON object with: 'description' (detailed description), "
            "'semantic_role' (one of: ui, diagram, flowchart, screenshot, chart, icon, other), "
            "'ui_elements' (list of buttons/fields), 'workflow_steps' (list of steps)."
        )
        
        response = httpx.post(
            ollama_url,
            json={
                "model": model,
                "prompt": prompt,
                "images": [img_b64],
                "stream": False,
                "format": "json"
            },
            timeout=30.0
        )
        
        if response.status_code == 200:
            res_data = response.json()
            res_text = res_data.get("response", "")
            try:
                parsed = json.loads(res_text)
                analysis["description"] = parsed.get("description", analysis["description"])
                analysis["semantic_role"] = parsed.get("semantic_role", analysis["semantic_role"])
                analysis["ui_elements"] = parsed.get("ui_elements", [])
                analysis["workflow_steps"] = parsed.get("workflow_steps", [])
            except Exception:
                analysis["description"] = res_text
    except Exception as e:
        log.warning(f"VLM analysis failed for {image_path.name}: {e}. Falling back to OCR.")
        
    return analysis


# ── Chunk Data Model ──────────────────────────────────────────────────────────

@dataclass
class Chunk:
    id: str
    source_file: str
    product: str
    module: str
    section: str
    subsection: str
    text: str
    tables: list[dict]
    images: list[dict]
    language: str
    token_count: int
    page_start: int
    page_end: int
    chunk_index: int
    breadcrumb: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def make_chunk_id(source_file: str, index: int, text: str) -> str:
    """Generate unique SHA-256 hash matching schema requirement."""
    raw = f"{source_file}::{index}::{text[:100]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ── Chunking Logic ───────────────────────────────────────────────────────────

def chunk_cleaned_document(
    md_path: Path,
    meta_path: Path,
    cfg: dict
) -> list[Chunk]:
    """Chunks a cleaned markdown file, enriching with VLM image and tables."""
    chunks: list[Chunk] = []
    
    # Load metadata
    if not meta_path.exists():
        log.warning(f"Metadata not found for {md_path.name}. Skipping.")
        return chunks
        
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
        
    source_file = meta.get("source_file", str(md_path))
    pages = meta.get("pages", [])
    
    chunk_cfg = cfg.get("chunking", {})
    min_tok = chunk_cfg.get("min_tokens", 150)
    max_tok = chunk_cfg.get("max_tokens", 512)
    overlap = chunk_cfg.get("overlap_tokens", 50)
    
    # Process page-by-page to preserve hierarchy and links
    current_text = ""
    current_images = []
    current_tables = []
    page_start = 1
    chunk_idx = 0
    
    for page in pages:
        p_num = page.get("page_number", 1)
        p_text = page.get("text", "")
        
        # Analyze page images if any
        page_images = page.get("images", [])
        for img_rel in page_images:
            img_path = ROOT / img_rel
            if img_path.exists():
                analysis = analyze_image_with_vlm(img_path, cfg)
                current_images.append(analysis)
                
        # Fetch page tables
        page_tables = page.get("tables", [])
        for tbl in page_tables:
            if isinstance(tbl, dict):
                current_tables.append(tbl)
            elif isinstance(tbl, list):
                current_tables.append({"headers": [], "rows": tbl})
                
        current_text += "\n\n" + p_text
        current_tokens = count_tokens(current_text)
        
        # If we exceed max tokens, split and yield
        if current_tokens >= max_tok:
            # Clean and finalize text
            clean_txt = current_text.strip()
            tok_cnt = count_tokens(clean_txt)
            
            # Find headings in this chunk to infer section/subsection
            headings = re.findall(r'^#{1,4}\s+(.+)$', clean_txt, re.MULTILINE)
            section = headings[0] if len(headings) > 0 else meta.get("section", "General")
            subsection = headings[-1] if len(headings) > 1 else meta.get("subsection", "Overview")
            
            ch_id = make_chunk_id(source_file, chunk_idx, clean_txt)
            chunks.append(Chunk(
                id=ch_id,
                source_file=source_file,
                product=meta.get("product", "Cegid Retail"),
                module=meta.get("module", "General"),
                section=section,
                subsection=subsection,
                breadcrumb=f"{meta.get('product', 'Cegid Retail')} > {section} > {subsection}",
                text=clean_txt,
                tables=current_tables,
                images=current_images,
                language="fr" if "fra" in cfg.get("extraction", {}).get("ocr_language", "fra") else "en",
                token_count=tok_cnt,
                page_start=page_start,
                page_end=p_num,
                chunk_index=chunk_idx
            ))
            
            chunk_idx += 1
            # Keep overlap context
            overlap_words = current_text.split()[-overlap:]
            current_text = " ".join(overlap_words)
            current_images = [] # images don't duplicate
            current_tables = []
            page_start = p_num
            
    # Flush remaining text
    clean_txt = current_text.strip()
    if clean_txt and count_tokens(clean_txt) >= min_tok:
        tok_cnt = count_tokens(clean_txt)
        headings = re.findall(r'^#{1,4}\s+(.+)$', clean_txt, re.MULTILINE)
        section = headings[0] if len(headings) > 0 else meta.get("section", "General")
        subsection = headings[-1] if len(headings) > 1 else meta.get("subsection", "Overview")
        
        ch_id = make_chunk_id(source_file, chunk_idx, clean_txt)
        chunks.append(Chunk(
            id=ch_id,
            source_file=source_file,
            product=meta.get("product", "Cegid Retail"),
            module=meta.get("module", "General"),
            section=section,
            subsection=subsection,
            breadcrumb=f"{meta.get('product', 'Cegid Retail')} > {section} > {subsection}",
            text=clean_txt,
            tables=current_tables,
            images=current_images,
            language="fr" if "fra" in cfg.get("extraction", {}).get("ocr_language", "fra") else "en",
            token_count=tok_cnt,
            page_start=page_start,
            page_end=len(pages),
            chunk_index=chunk_idx
        ))
        
    return chunks


# ── Entry Point ───────────────────────────────────────────────────────────────

def main() -> None:
    cfg = load_config()
    
    cleaned_dir = ROOT / "extracted" / "cleaned_markdown"
    meta_dir = ROOT / "extracted" / "metadata"
    raw_dir = ROOT / "dataset" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    
    md_files = sorted(cleaned_dir.glob("*.md"))
    if not md_files:
        console.print(f"[yellow]No cleaned markdown found. Run 02_clean_and_deduplicate.py first.[/yellow]")
        return
        
    console.print(f"\n[bold cyan]Phase 3 — Semantic Chunking & VLM Integration[/bold cyan]")
    console.print(f"Chunking [bold]{len(md_files)}[/bold] cleaned markdown file(s).\n")
    
    total_chunks = 0
    all_stats = []
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Chunking & Vision Analysis...", total=len(md_files))
        
        for md_path in md_files:
            progress.update(task, description=f"[cyan]{md_path.name[:50]}[/cyan]")
            meta_path = meta_dir / f"{md_path.stem}.json"
            
            chunks = chunk_cleaned_document(md_path, meta_path, cfg)
            
            out_path = raw_dir / f"{md_path.stem}_chunks.jsonl"
            with open(out_path, "w", encoding="utf-8") as f:
                for chunk in chunks:
                    f.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
                    
            total_chunks += len(chunks)
            token_counts = [c.token_count for c in chunks]
            all_stats.append({
                "file": md_path.stem,
                "num_chunks": len(chunks),
                "avg_tokens": round(sum(token_counts) / max(len(token_counts), 1), 1) if token_counts else 0
            })
            progress.advance(task)
            
    # Save chunking stats
    stats_path = ROOT / "extracted" / "metadata" / "chunking_stats.json"
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump({"total_chunks": total_chunks, "documents": all_stats}, f, indent=2)
        
    console.print(f"\n[bold green][OK] Phase 3 complete.[/bold green] Generated {total_chunks} chunks.")
    console.print(f"[dim]Stats -> {stats_path}[/dim]\n")


if __name__ == "__main__":
    main()
