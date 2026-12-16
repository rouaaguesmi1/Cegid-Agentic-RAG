"""
Phase 1 — PDF Extraction Pipeline
===================================
Processes all PDFs in fine_tuned/data/ using a multi-backend fallback chain:
  Docling -> Marker -> PyMuPDF -> pdfplumber

Outputs per PDF:
  - extracted/markdown/<stem>.md
  - extracted/tables/<stem>.jsonl
  - extracted/images/<stem>/page_<N>_img_<I>.png
  - extracted/metadata/<stem>.json
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)


# ── Data Models ───────────────────────────────────────────────────────────────

@dataclass
class ExtractedPage:
    page_number: int
    text: str
    headings: list[str]
    tables: list[dict]
    images: list[str]          # paths relative to extracted/images/
    captions: list[str]
    code_snippets: list[str]
    warnings: list[str]
    notes: list[str]


@dataclass
class ExtractedDocument:
    source_file: str
    total_pages: int
    product: str = ""
    version: str = ""
    section: str = ""
    subsection: str = ""
    backend_used: str = ""
    pages: list[ExtractedPage] = field(default_factory=list)
    raw_markdown: str = ""

    def to_metadata(self) -> dict:
        return {
            "source_file": self.source_file,
            "total_pages": self.total_pages,
            "product": self.product,
            "version": self.version,
            "section": self.section,
            "subsection": self.subsection,
            "backend_used": self.backend_used,
            "pages": [asdict(p) for p in self.pages],
        }


# ── Config Loader ────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "extraction_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


# ── Version & Section Detection ──────────────────────────────────────────────

_VERSION_PATTERNS = [
    re.compile(r'Y\d+(\.\d+)*', re.IGNORECASE),
    re.compile(r'v\d+(\.\d+)*', re.IGNORECASE),
    re.compile(r'\d{4}\.\d+'),
]

_HEADING_RE = re.compile(r'^#{1,6}\s+(.+)', re.MULTILINE)
_WARNING_RE = re.compile(r'(?:⚠|WARNING|AVERTISSEMENT|ATTENTION)[:\s]+(.+)', re.IGNORECASE)
_NOTE_RE    = re.compile(r'(?:📝|NOTE|REMARQUE|INFO)[:\s]+(.+)', re.IGNORECASE)
_CODE_RE    = re.compile(r'```[\s\S]*?```', re.MULTILINE)


def detect_version(text: str) -> str:
    for pat in _VERSION_PATTERNS:
        m = pat.search(text)
        if m:
            return m.group(0)
    return ""


def extract_special_elements(text: str) -> dict:
    return {
        "headings":      _HEADING_RE.findall(text),
        "warnings":      _WARNING_RE.findall(text),
        "notes":         _NOTE_RE.findall(text),
        "code_snippets": _CODE_RE.findall(text),
    }


# ── Backend: Docling ─────────────────────────────────────────────────────────

def extract_with_docling(pdf_path: Path, images_dir: Path) -> ExtractedDocument | None:
    try:
        from docling.document_converter import DocumentConverter
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode

        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = True
        pipeline_options.do_table_structure = True
        pipeline_options.table_structure_options.mode = TableFormerMode.ACCURATE

        converter = DocumentConverter()
        result = converter.convert(str(pdf_path))
        doc = result.document

        markdown_text = doc.export_to_markdown()
        elems = extract_special_elements(markdown_text)

        # Extract tables
        tables = []
        for tbl in doc.tables:
            try:
                df = tbl.export_to_dataframe()
                tables.append(df.to_dict(orient="records"))
            except Exception:
                tables.append({"raw": str(tbl)})

        # Extract images
        image_paths = []
        images_dir.mkdir(parents=True, exist_ok=True)
        for i, pic in enumerate(doc.pictures):
            try:
                img_path = images_dir / f"docling_img_{i:03d}.png"
                pic.get_image(result).save(str(img_path))
                image_paths.append(str(img_path.relative_to(ROOT)))
            except Exception:
                pass

        version = detect_version(markdown_text[:500])

        page = ExtractedPage(
            page_number=0,
            text=markdown_text,
            headings=elems["headings"],
            tables=tables,
            images=image_paths,
            captions=[],
            code_snippets=elems["code_snippets"],
            warnings=elems["warnings"],
            notes=elems["notes"],
        )

        return ExtractedDocument(
            source_file=str(pdf_path),
            total_pages=len(doc.pages) if hasattr(doc, "pages") else 1,
            version=version,
            backend_used="docling",
            pages=[page],
            raw_markdown=markdown_text,
        )

    except ImportError:
        log.warning("Docling not installed — skipping.")
        return None
    except Exception as e:
        log.warning(f"Docling failed on {pdf_path.name}: {e}")
        return None


# ── Backend: Marker ──────────────────────────────────────────────────────────

def extract_with_marker(pdf_path: Path, images_dir: Path) -> ExtractedDocument | None:
    try:
        from marker.convert import convert_single_pdf
        from marker.models import load_all_models

        models = load_all_models()
        full_text, images, metadata = convert_single_pdf(str(pdf_path), models)

        # Save extracted images
        image_paths = []
        images_dir.mkdir(parents=True, exist_ok=True)
        for img_name, img in images.items():
            img_path = images_dir / f"marker_{img_name}"
            img.save(str(img_path))
            image_paths.append(str(img_path.relative_to(ROOT)))

        elems = extract_special_elements(full_text)
        version = detect_version(full_text[:500])

        page = ExtractedPage(
            page_number=0,
            text=full_text,
            headings=elems["headings"],
            tables=[],
            images=image_paths,
            captions=[],
            code_snippets=elems["code_snippets"],
            warnings=elems["warnings"],
            notes=elems["notes"],
        )

        return ExtractedDocument(
            source_file=str(pdf_path),
            total_pages=metadata.get("pages", 1),
            version=version,
            backend_used="marker",
            pages=[page],
            raw_markdown=full_text,
        )

    except ImportError:
        log.warning("Marker not installed — skipping.")
        return None
    except Exception as e:
        log.warning(f"Marker failed on {pdf_path.name}: {e}")
        return None


# ── Backend: PyMuPDF ─────────────────────────────────────────────────────────

def extract_with_pymupdf(pdf_path: Path, images_dir: Path) -> ExtractedDocument | None:
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(pdf_path))
        images_dir.mkdir(parents=True, exist_ok=True)
        all_markdown = []
        pages: list[ExtractedPage] = []

        for page_num, page in enumerate(doc):
            # Text with blocks
            blocks = page.get_text("dict")["blocks"]
            page_text_parts = []
            headings, captions = [], []

            for block in blocks:
                if block.get("type") == 0:  # text block
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            text = span["text"].strip()
                            if not text:
                                continue
                            size = span.get("size", 11)
                            flags = span.get("flags", 0)
                            bold = bool(flags & 2**4)

                            if size >= 16 or (size >= 13 and bold):
                                headings.append(text)
                                page_text_parts.append(f"## {text}")
                            elif size >= 13:
                                headings.append(text)
                                page_text_parts.append(f"### {text}")
                            else:
                                page_text_parts.append(text)

            # Images on this page
            image_list = page.get_images(full=True)
            img_paths = []
            for img_idx, img_info in enumerate(image_list):
                xref = img_info[0]
                try:
                    base_image = doc.extract_image(xref)
                    img_bytes = base_image["image"]
                    ext = base_image["ext"]
                    img_path = images_dir / f"page_{page_num:03d}_img_{img_idx:02d}.{ext}"
                    img_path.write_bytes(img_bytes)
                    img_paths.append(str(img_path.relative_to(ROOT)))
                except Exception:
                    pass

            page_text = "\n".join(page_text_parts)
            elems = extract_special_elements(page_text)
            all_markdown.append(page_text)

            pages.append(ExtractedPage(
                page_number=page_num + 1,
                text=page_text,
                headings=headings,
                tables=[],
                images=img_paths,
                captions=captions,
                code_snippets=elems["code_snippets"],
                warnings=elems["warnings"],
                notes=elems["notes"],
            ))

        doc.close()
        full_text = "\n\n---\n\n".join(all_markdown)
        version = detect_version(full_text[:1000])

        return ExtractedDocument(
            source_file=str(pdf_path),
            total_pages=len(pages),
            version=version,
            backend_used="pymupdf",
            pages=pages,
            raw_markdown=full_text,
        )

    except ImportError:
        log.warning("PyMuPDF not installed — skipping.")
        return None
    except Exception as e:
        log.warning(f"PyMuPDF failed on {pdf_path.name}: {e}")
        return None


# ── Backend: pdfplumber ──────────────────────────────────────────────────────

def extract_with_pdfplumber(pdf_path: Path, images_dir: Path) -> ExtractedDocument | None:
    try:
        import pdfplumber

        pages: list[ExtractedPage] = []
        all_text_parts = []

        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_num, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                tables = []
                for tbl in page.extract_tables():
                    if tbl:
                        rows = [row for row in tbl if any(c for c in row if c)]
                        tables.append({"rows": rows})

                elems = extract_special_elements(text)
                all_text_parts.append(text)

                pages.append(ExtractedPage(
                    page_number=page_num + 1,
                    text=text,
                    headings=elems["headings"],
                    tables=tables,
                    images=[],
                    captions=[],
                    code_snippets=elems["code_snippets"],
                    warnings=elems["warnings"],
                    notes=elems["notes"],
                ))

        full_text = "\n\n".join(all_text_parts)
        version = detect_version(full_text[:1000])

        return ExtractedDocument(
            source_file=str(pdf_path),
            total_pages=len(pages),
            version=version,
            backend_used="pdfplumber",
            pages=pages,
            raw_markdown=full_text,
        )

    except ImportError:
        log.warning("pdfplumber not installed — skipping.")
        return None
    except Exception as e:
        log.warning(f"pdfplumber failed on {pdf_path.name}: {e}")
        return None


# ── Main Extraction Dispatcher ───────────────────────────────────────────────

BACKENDS = {
    "docling":    extract_with_docling,
    "marker":     extract_with_marker,
    "pymupdf":    extract_with_pymupdf,
    "pdfplumber": extract_with_pdfplumber,
}


def extract_pdf(pdf_path: Path, cfg: dict) -> ExtractedDocument | None:
    """Try each backend in order until one succeeds."""
    stem = pdf_path.stem
    images_dir = ROOT / "extracted" / "images" / stem
    backend_order = cfg.get("extraction", {}).get("backends",
                    ["docling", "marker", "pymupdf", "pdfplumber"])

    for backend_name in backend_order:
        fn = BACKENDS.get(backend_name)
        if fn is None:
            continue
        result = fn(pdf_path, images_dir)
        if result is not None:
            log.info(f"  [OK] {pdf_path.name} -> extracted via {backend_name}")
            return result

    log.error(f"  ✗ All backends failed for {pdf_path.name}")
    return None


# ── Save Outputs ─────────────────────────────────────────────────────────────

def save_outputs(doc: ExtractedDocument, cfg: dict) -> None:
    stem = Path(doc.source_file).stem
    md_dir   = ROOT / cfg.get("paths", {}).get("output_markdown", "extracted/markdown")
    tbl_dir  = ROOT / cfg.get("paths", {}).get("output_tables",   "extracted/tables")
    meta_dir = ROOT / cfg.get("paths", {}).get("output_metadata", "extracted/metadata")

    for d in [md_dir, tbl_dir, meta_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # Markdown
    md_path = md_dir / f"{stem}.md"
    md_path.write_text(doc.raw_markdown, encoding="utf-8")

    # Tables (JSONL)
    all_tables = []
    for page in doc.pages:
        for tbl in page.tables:
            all_tables.append({
                "source_file": doc.source_file,
                "page_number": page.page_number,
                "table": tbl,
            })
    if all_tables:
        tbl_path = tbl_dir / f"{stem}.jsonl"
        with open(tbl_path, "w", encoding="utf-8") as f:
            for row in all_tables:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Metadata JSON
    meta = doc.to_metadata()
    meta_path = meta_dir / f"{stem}.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


# ── Entry Point ───────────────────────────────────────────────────────────────

def main() -> None:
    cfg = load_config()
    data_dir = ROOT / cfg.get("paths", {}).get("data_dir", "data")

    pdf_files = sorted(data_dir.rglob("*.pdf"))
    if not pdf_files:
        console.print(f"[yellow]No PDF files found in {data_dir}[/yellow]")
        console.print("[dim]Place your Cegid PDFs in: fine_tuned/data/[/dim]")
        return

    console.print(f"\n[bold cyan]Phase 1 — PDF Extraction[/bold cyan]")
    console.print(f"Found [bold]{len(pdf_files)}[/bold] PDF(s) in [dim]{data_dir}[/dim]\n")

    results: list[dict[str, Any]] = []
    failed: list[str] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Extracting PDFs...", total=len(pdf_files))

        for pdf_path in pdf_files:
            progress.update(task, description=f"[cyan]{pdf_path.name[:50]}[/cyan]")
            try:
                doc = extract_pdf(pdf_path, cfg)
                if doc:
                    save_outputs(doc, cfg)
                    results.append({
                        "file": pdf_path.name,
                        "pages": doc.total_pages,
                        "backend": doc.backend_used,
                        "version": doc.version,
                        "images": sum(len(p.images) for p in doc.pages),
                        "tables": sum(len(p.tables) for p in doc.pages),
                    })
                else:
                    failed.append(pdf_path.name)
            except Exception as e:
                log.error(f"Unexpected error on {pdf_path.name}: {traceback.format_exc()}")
                failed.append(pdf_path.name)
            progress.advance(task)

    # Summary table
    table = Table(title="Extraction Summary", show_lines=True)
    table.add_column("File", style="cyan", no_wrap=False)
    table.add_column("Pages", justify="right")
    table.add_column("Backend", style="green")
    table.add_column("Version")
    table.add_column("Images", justify="right")
    table.add_column("Tables", justify="right")
    for r in results:
        table.add_row(r["file"], str(r["pages"]), r["backend"],
                      r["version"] or "—", str(r["images"]), str(r["tables"]))
    console.print(table)

    if failed:
        console.print(f"\n[red]Failed:[/red] {', '.join(failed)}")

    # Write summary
    summary_path = ROOT / "extracted" / "metadata" / "extraction_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"succeeded": results, "failed": failed}, f, indent=2, ensure_ascii=False)

    console.print(f"\n[bold green]DONE: Phase 1 complete.[/bold green] "
                  f"{len(results)}/{len(pdf_files)} PDFs extracted.")
    console.print(f"[dim]Summary -> {summary_path}[/dim]\n")


if __name__ == "__main__":
    main()
