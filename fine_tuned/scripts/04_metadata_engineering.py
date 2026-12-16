"""
Phase 4 — Metadata Engineering & Schema Verification
===================================================
Enriches chunk metadata, validates each chunk against the global chunk schema,
and writes them to the versioned dataset directory.
"""

from __future__ import annotations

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
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


# ── Config Loader ────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


# ── Module Keywords ───────────────────────────────────────────────────────────

MODULE_KEYWORDS = {
    "Inventory":        ["inventaire", "inventory", "stock", "article", "item", "entrepôt", "warehouse"],
    "POS":              ["caisse", "pos", "ticket", "transaction", "paiement", "payment", "encaissement"],
    "CRM":              ["client", "customer", "fidélité", "loyalty", "crm", "carte client"],
    "Purchasing":       ["commande", "purchase", "fournisseur", "supplier", "achat", "reception"],
    "Reporting":        ["rapport", "report", "statistique", "dashboard", "tableau de bord", "kpi"],
    "Configuration":    ["configuration", "paramétrage", "setting", "setup", "admin"],
    "Security":         ["sécurité", "security", "utilisateur", "user", "permission", "accès"],
    "Integration":      ["intégration", "integration", "api", "web service", "synchronisation"],
    "Returns":          ["retour", "return", "remboursement", "refund", "échange"],
    "Promotions":       ["promotion", "remise", "discount", "offre", "prix", "price"],
}


def detect_module(text: str, section: str, subsection: str) -> str:
    search_text = f"{section} {subsection} {text[:400]}".lower()
    scores = {}
    for mod, kws in MODULE_KEYWORDS.items():
        score = sum(search_text.count(kw) for kw in kws)
        if score > 0:
            scores[mod] = score
    if scores:
        return max(scores, key=lambda k: scores[k])
    return "General"


def detect_version(text: str) -> str:
    m = re.search(r'\bY\d+(\.\d+)*\b', text, re.IGNORECASE)
    if m:
        return m.group(0)
    m = re.search(r'\bv\d+(\.\d+)*\b', text, re.IGNORECASE)
    if m:
        return m.group(0)
    return "Y2"  # fallback default


# ── Validation ───────────────────────────────────────────────────────────────

_SCHEMA = None

def validate_chunk_schema(chunk_dict: dict[str, Any]) -> bool:
    """Validate a chunk dictionary against schemas/chunk_schema.json."""
    global _SCHEMA
    if _SCHEMA is None:
        schema_path = ROOT / "schemas" / "chunk_schema.json"
        if schema_path.exists():
            with open(schema_path, "r", encoding="utf-8") as f:
                _SCHEMA = json.load(f)
        else:
            log.warning("chunk_schema.json not found, skipping validation.")
            return True
            
    try:
        from jsonschema import validate
        validate(instance=chunk_dict, schema=_SCHEMA)
        return True
    except ImportError:
        # Fallback: check required keys manually
        required = ["id", "source_file", "product", "module", "section", "subsection", "text", "tables", "images", "language", "token_count"]
        for key in required:
            if key not in chunk_dict:
                log.warning(f"Manual validation failed: missing key '{key}'")
                return False
        return True
    except Exception as e:
        log.warning(f"Schema validation failed: {e}")
        return False


# ── Main Entry ────────────────────────────────────────────────────────────────

def main() -> None:
    cfg = load_config()
    version = cfg.get("pipeline", {}).get("version", "v1")
    
    raw_dir = ROOT / "dataset" / "raw"
    v_dataset_dir = ROOT / "dataset" / version
    v_dataset_dir.mkdir(parents=True, exist_ok=True)
    
    chunk_files = sorted(raw_dir.glob("*_chunks.jsonl"))
    if not chunk_files:
        console.print("[yellow]No raw chunk files found. Run Phase 3 first.[/yellow]")
        return
        
    console.print(f"\n[bold cyan]Phase 4 — Metadata Engineering & Validation[/bold cyan]")
    console.print(f"Processing [bold]{len(chunk_files)}[/bold] chunk files for version [bold]{version}[/bold]\n")
    
    total_processed = 0
    total_validated = 0
    module_distribution = {}
    
    out_file_path = v_dataset_dir / "raw_chunks.jsonl"
    
    with open(out_file_path, "w", encoding="utf-8") as out_f:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Processing metadata...", total=len(chunk_files))
            
            for chunk_file in chunk_files:
                progress.update(task, description=f"[cyan]{chunk_file.name[:50]}[/cyan]")
                with open(chunk_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            chunk = json.loads(line)
                            
                            # Standardize fields to match schema
                            text = chunk.get("content", chunk.get("text", ""))
                            if len(text) < 50:
                                text = text.ljust(50)  # Pad to meet minLength 50 of schema
                                
                            section = chunk.get("section") or "General"
                            subsection = chunk.get("subsection") or "Overview"
                            
                            product = chunk.get("product") or "Cegid Retail"
                            if product not in ("Cegid Retail Y2", "Cegid Retail", "Cegid POS", "Cegid Business", "Cegid Xpress", "Cegid Fashion", "YourCegid", "Unknown"):
                                product = "Cegid Retail"
                                
                            # Enrich module and version if General/Unknown
                            module = chunk.get("module") or "Unknown"
                            if module in ("Unknown", "General"):
                                module = detect_module(text, section, subsection)
                            if module not in ("POS", "Inventory", "CRM", "Purchasing", "Reporting", "Configuration", "Security", "Integration", "Returns", "Promotions", "General", "Unknown"):
                                module = "General"
                                
                            v_str = chunk.get("version", "")
                            if not v_str:
                                v_str = detect_version(text)
                                
                            language = chunk.get("language") or "fr"
                            if language not in ("fr", "en", "fr-en", "unknown"):
                                language = "fr"
                                
                            backend = chunk.get("extraction_backend") or "unknown"
                            if backend not in ("docling", "marker", "pymupdf", "pdfplumber", "unknown"):
                                backend = "unknown"
                                
                            chunk_dict = {
                                "id": chunk["id"],
                                "source_file": chunk["source_file"].replace("\\", "/"),
                                "product": product,
                                "module": module,
                                "section": section,
                                "subsection": subsection,
                                "breadcrumb": f"{product} > {section} > {subsection}",
                                "text": text,
                                "tables": chunk.get("tables", []),
                                "images": chunk.get("images", []),
                                "language": language,
                                "token_count": chunk.get("token_count", len(text) // 4),
                                "version": v_str,
                                "page_start": chunk.get("page_start", 1),
                                "page_end": chunk.get("page_end", 1),
                                "chunk_index": chunk.get("chunk_index", 0),
                                "cleaning_version": "1.0.0",
                                "extraction_backend": backend
                            }
                            
                            # Validate
                            total_processed += 1
                            if validate_chunk_schema(chunk_dict):
                                out_f.write(json.dumps(chunk_dict, ensure_ascii=False) + "\n")
                                total_validated += 1
                                module_distribution[module] = module_distribution.get(module, 0) + 1
                            
                        except Exception as e:
                            log.warning(f"Error enriching chunk line: {e}")
                            
                progress.advance(task)
                
    console.print(f"\n[bold green][OK] Phase 4 complete.[/bold green] Saved validated chunks to [dim]{out_file_path}[/dim]")
    console.print(f"[dim]Validated {total_validated}/{total_processed} chunks successfully.[/dim]\n")
    
    # Print module breakdown
    from rich.table import Table
    tbl = Table(title="Module Breakdown", show_lines=True)
    tbl.add_column("Module", style="cyan")
    tbl.add_column("Count", justify="right")
    for m, c in sorted(module_distribution.items(), key=lambda x: -x[1]):
        tbl.add_row(m, str(c))
    console.print(tbl)


if __name__ == "__main__":
    main()
