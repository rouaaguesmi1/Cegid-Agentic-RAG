"""
INGESTION PIPELINE

  1. Read each page with PyMuPDF: tables, then the text outside them
     (line positions and font sizes give paragraphs and headings).
     pdfplumber does the same about 50x slower; it is only the fallback.
  2. OCR pages that have images but no text, when Tesseract is installed.
  3. Drop running headers/footers, clean, detect language, chunk.
  4. Embed, upsert, then delete the source's stale chunks. In that order, so
     a failure at any point leaves the previous version searchable.
  5. Save embedded images, rebuild BM25, clear cached answers.

Unstructured is the last resort, for PDFs neither library can open.
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Optional

import pdfplumber

import config
from core.embed.embedder import embed_texts
from core.images.image_store import delete_images_for_source, save_images
from core.language.translator import detect_language
from core.retrieval.bm25 import build_index
from infra.cache import query_cache
from infra.vector_store import delete_stale_chunks, upsert_chunks
from ingestion.chunker import adaptive_chunk, chunk_table, last_section
from ingestion.cleaner import clean_text
from multimodal.ocr import ocr_image, ocr_unavailable_reason
from multimodal.table_extractor import extract_page_tables, extract_pymupdf_tables

_logger = logging.getLogger(__name__)

_HEADING_RATIO    = 1.15     # font size relative to the document's body text
_MIN_LANG_CHARS   = 120      # shorter pages inherit the document language
_MARGIN           = 0.10     # top/bottom share of the page where headers and footers live
_MIN_REPEAT_PAGES = 4        # for running headers and decorative images


# ── Public API ────────────────────────────────────────────────────────

def ingest_pdf(
    pdf_path: str | Path,
    source_name: Optional[str] = None,
    *,
    collection_name: str = config.COLLECTION_NAME,
    index_only: bool = False,
    prepared: tuple[list[dict], dict] | None = None,
) -> dict:
    """
    Ingest one PDF, replacing any previous version of the same source.

    index_only: write to the vector collection and nothing else (no images, no
    BM25 rebuild, no cache invalidation). Used to build a side collection.
    prepared: the result of extract_chunks() when it already ran (e.g. in a worker).

    Returns {source, chunks_stored, tables, pages_processed, images_extracted, errors}.
    """
    pdf_path = Path(pdf_path)
    source   = source_name or pdf_path.name
    _logger.info("Starting ingestion for: %s", source)

    chunks, info = prepared if prepared is not None else extract_chunks(pdf_path, source)
    errors = info["errors"]
    result = {
        "source":           source,
        "chunks_stored":    0,
        "tables":           info["tables"],
        "pages_processed":  info["pages"],
        "images_extracted": 0,
        "errors":           errors,
    }
    if not chunks:
        # Keep whatever was indexed before: an unreadable file is not a deletion.
        _logger.warning("No chunks produced for %s: %s", source, errors)
        return result

    embeddings = embed_texts([embedding_text(c) for c in chunks])
    result["chunks_stored"] = upsert_chunks(chunks, embeddings, collection_name)
    delete_stale_chunks(source, (c["id"] for c in chunks), collection_name)

    if not index_only:
        try:
            result["images_extracted"] = _extract_and_save_images(pdf_path, source)
        except Exception as e:
            errors.append(f"Image extraction failed: {e}")
            _logger.warning("Image extraction failed for %s: %s", source, e)
        build_index()
        query_cache.clear()

    _logger.info("Ingestion complete: %s: %d chunks, %d tables, %d pages, %d warnings",
                 source, len(chunks), info["tables"], info["pages"], len(errors))
    return result


def embedding_text(chunk: dict) -> str:
    """
    What gets embedded: the chunk plus its document title and section.

    A chunk like "set it in the Administration menu" is otherwise unfindable by
    topic. Only the embedding sees this header; the stored text is unchanged.
    """
    meta  = chunk["metadata"]
    title = re.sub(r"[_\s]+", " ", Path(meta["source"]).stem).strip()
    parts = [title] + ([meta["section_title"]] if meta.get("section_title") else [])
    return " > ".join(parts) + "\n\n" + chunk["text"]


def extract_chunks(pdf_path: str | Path, source: str) -> tuple[list[dict], dict]:
    """
    Read and chunk a PDF without embedding or storing anything.
    Returns (chunks, {"pages", "tables", "errors"}).
    """
    errors: list[str] = []
    pages = None
    for reader in (_read_with_pymupdf, _read_with_pdfplumber):
        try:
            pages = reader(Path(pdf_path), errors)
            break
        except Exception as e:
            errors.append(f"{reader.__name__} could not read the file ({e})")
            _logger.warning("%s failed for %s: %s", reader.__name__, source, e)
    if pages is None:
        pages = _read_with_unstructured(Path(pdf_path), errors)

    for p in pages:
        p["text"] = clean_text(p["text"])
    doc_language = detect_language(" ".join(p["text"] for p in pages)[:20_000])

    chunks: list[dict] = []
    section, n_tables = "", 0
    for p in pages:
        text     = p["text"]
        language = detect_language(text) if len(text) >= _MIN_LANG_CHARS else doc_language
        if text:
            chunks.extend(adaptive_chunk(text, source, p["page"], language, section))
            section = last_section(text, section)
        for t in p["tables"]:
            n_tables += 1
            chunks.extend(chunk_table(clean_text(t["markdown"]), source, p["page"],
                                      language, t["table_index"]))

    return chunks, {"pages": len(pages), "tables": n_tables, "errors": errors}


# ── PyMuPDF extraction (primary) ──────────────────────────────────────

def _read_with_pymupdf(pdf_path: Path, errors: list[str]) -> list[dict]:
    """[{"page", "text", "tables"}] for every page."""
    import fitz

    raw: list[dict] = []
    scanned: list[dict] = []
    failed: list[int] = []
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            raise ValueError("the PDF is password-protected")
        for num, page in enumerate(doc, start=1):
            entry = {"page": num, "height": float(page.rect.height), "lines": [], "tables": [], "ocr": ""}
            raw.append(entry)
            try:
                if not page.get_text("text").strip():
                    # No text layer: no table to find; maybe a scan.
                    if _has_visible_content(page):
                        scanned.append(entry)
                    continue
                try:
                    entry["tables"] = extract_pymupdf_tables(page, num)
                except Exception as e:
                    errors.append(f"Page {num}: table extraction failed ({e})")
                entry["lines"] = _pymupdf_lines(page, [t["bbox"] for t in entry["tables"]])
            except Exception as e:
                failed.append(num)
                _logger.warning("Page %d of %s failed: %s", num, pdf_path.name, e)
        _ocr_pages(doc, scanned, pdf_path.name)
    unread = [e["page"] for e in scanned if not e["ocr"]]
    return _finish_pages(raw, failed, unread, errors)


def _has_visible_content(page) -> bool:
    """
    Something to OCR on a page without a text layer: an image, or vector
    drawings (some scanners and print-to-PDF tools draw the glyphs as paths).
    """
    if page.get_images():
        return True
    try:
        return len(page.read_contents()) > 200       # a blank page has a near-empty stream
    except Exception:
        return True


def _ocr_pages(doc, entries: list[dict], name: str) -> None:
    """
    OCR scanned pages, several at a time: Tesseract is a separate process, so
    threads run in parallel. Pages are rendered in small batches to bound memory.
    """
    if not entries or ocr_unavailable_reason():
        return
    import os
    from concurrent.futures import ThreadPoolExecutor

    workers = max(1, int(os.getenv("OCR_WORKERS", os.cpu_count() or 1)))
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")   # one core per Tesseract process
    _logger.info("OCR of %d scanned page(s) of %s with %d workers", len(entries), name, workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(entries), workers * 2):
            batch = entries[start:start + workers * 2]
            images = []
            for entry in batch:
                try:
                    images.append(doc[entry["page"] - 1].get_pixmap(dpi=200).tobytes("png"))
                except Exception as e:
                    _logger.warning("Rendering page %d of %s failed: %s", entry["page"], name, e)
                    images.append(b"")
            for entry, text in zip(batch, pool.map(lambda b: ocr_image(b) if b else "", images), strict=True):
                entry["ocr"] = text


def _pymupdf_lines(page, exclude: list[tuple]) -> list[dict]:
    """Same shape as _page_lines: visual rows {"text", "top", "bottom", "size"}."""
    def outside(bbox) -> bool:
        x, y = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for x0, top, x1, bottom in exclude)

    pieces = []
    for block in page.get_text("dict", sort=True)["blocks"]:
        for line in block.get("lines", []):
            if line.get("dir", (1, 0))[0] < 0.9:          # vertical / rotated text
                continue
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans or not outside(line["bbox"]):
                continue
            text  = _join_spans(spans)
            chars = sum(len(s["text"].strip()) for s in spans)
            pieces.append({
                "text":   text,
                "x0":     line["bbox"][0],
                "top":    line["bbox"][1],
                "bottom": line["bbox"][3],
                "size":   sum(s["size"] * len(s["text"].strip()) for s in spans) / max(chars, 1),
            })
    pieces.sort(key=lambda p: (p["bottom"], p["x0"]))

    rows: list[list[dict]] = []
    for p in pieces:          # text on the same baseline forms one visual line
        if rows and abs(p["bottom"] - rows[-1][0]["bottom"]) <= 3:
            rows[-1].append(p)
        else:
            rows.append([p])

    lines = []
    for row in rows:
        row.sort(key=lambda p: p["x0"])
        chars = sum(len(p["text"]) for p in row)
        lines.append({
            "text":   " ".join(p["text"] for p in row),
            "top":    min(p["top"] for p in row),
            "bottom": max(p["bottom"] for p in row),
            "size":   sum(p["size"] * len(p["text"]) for p in row) / max(chars, 1),
        })
    return lines


def _join_spans(spans: list[dict]) -> str:
    """Spans split at every font change, often mid-word: add a space only at a real gap."""
    out = ""
    for prev, span in zip([None, *spans], spans, strict=False):
        piece = " ".join(span["text"].split())
        if prev is not None:
            gap = span["bbox"][0] - prev["bbox"][2]
            space = (prev["text"][-1:].isspace() or span["text"][:1].isspace()
                     or gap > 0.15 * min(prev["size"], span["size"]))
            out += " " if space else ""
        out += piece
    return out


# ── pdfplumber extraction (fallback) ──────────────────────────────────

def _read_with_pdfplumber(pdf_path: Path, errors: list[str]) -> list[dict]:
    """[{"page", "text", "tables"}] for every page."""
    raw: list[dict] = []
    unread: list[int] = []
    failed: list[int] = []

    with pdfplumber.open(str(pdf_path)) as pdf:
        for num, page in enumerate(pdf.pages, start=1):
            entry = {"page": num, "height": float(page.height), "lines": [], "tables": [], "ocr": ""}
            raw.append(entry)
            try:
                try:
                    entry["tables"] = extract_page_tables(page, num)
                except Exception as e:
                    errors.append(f"Page {num}: table extraction failed ({e})")
                entry["lines"] = _page_lines(page, [t["bbox"] for t in entry["tables"]])
                if not entry["lines"] and not entry["tables"] and page.images:
                    entry["ocr"] = _ocr_page(pdf_path, num)
                    if not entry["ocr"]:
                        unread.append(num)
            except Exception as e:
                failed.append(num)
                _logger.warning("Page %d of %s failed: %s", num, pdf_path.name, e)
            finally:
                page.close()
    return _finish_pages(raw, failed, unread, errors)


def _finish_pages(raw: list[dict], failed: list[int], unread: list[int],
                  errors: list[str]) -> list[dict]:
    """Shared by both readers: report problems, drop running lines, build page texts."""
    if failed:
        errors.append(f"{len(failed)} page(s) could not be read: {_page_list(failed)}")
    if unread:
        reason = ocr_unavailable_reason() or "OCR found no text"
        errors.append(f"{len(unread)} image-only page(s) not indexed: {_page_list(unread)}. {reason}")

    _drop_running_lines(raw)
    sizes = Counter()
    for entry in raw:
        for line in entry["lines"]:
            sizes[round(line["size"], 1)] += len(line["text"])
    body_size = sizes.most_common(1)[0][0] if sizes else 0

    return [
        {"page": e["page"], "tables": e["tables"],
         "text": e["ocr"] or _lines_to_text(e["lines"], body_size)}
        for e in raw
    ]


def _page_lines(page, exclude: list[tuple]) -> list[dict]:
    """Visual lines outside the `exclude` boxes: {"text", "top", "bottom", "size"}."""
    def outside(word) -> bool:
        x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for x0, top, x1, bottom in exclude)

    words = [w for w in page.extract_words(extra_attrs=["size"]) if outside(w)]
    words.sort(key=lambda w: (w["bottom"], w["x0"]))

    rows: list[list[dict]] = []
    for w in words:
        if rows and abs(w["bottom"] - rows[-1][0]["bottom"]) <= 3:
            rows[-1].append(w)
        else:
            rows.append([w])

    lines = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        chars = sum(len(w["text"]) for w in row)
        lines.append({
            "text":   " ".join(w["text"] for w in row),
            "top":    min(w["top"] for w in row),
            "bottom": max(w["bottom"] for w in row),
            "size":   sum(w["size"] * len(w["text"]) for w in row) / max(chars, 1),
        })
    return lines


def _lines_to_text(lines: list[dict], body_size: float) -> str:
    """Rebuild paragraphs from vertical gaps and mark larger lines as headings."""
    gaps    = [b["top"] - a["bottom"] for a, b in zip(lines, lines[1:], strict=False)]
    typical = median(gaps) if gaps else 0

    out: list[str] = []
    prev, prev_heading = None, False
    for line in lines:
        heading = _is_heading(line, body_size)
        gap     = line["top"] - prev["bottom"] if prev else 0
        height  = line["bottom"] - line["top"]
        if (heading and prev_heading and gap < height
                and abs(line["size"] - prev["size"]) < 0.5
                and len(out[-1]) + len(line["text"]) < 110):
            out[-1] += " " + line["text"]          # heading wrapped on two lines
        else:
            if prev and (heading or prev_heading or gap > max(0.5 * height, 1.6 * typical)):
                out.append("")
            out.append(f"## {line['text']}" if heading else line["text"])
        prev, prev_heading = line, heading
    return "\n".join(out)


def _is_heading(line: dict, body_size: float) -> bool:
    text = line["text"].strip()
    return (
        body_size > 0
        and not line.get("running")
        and line["size"] >= body_size * _HEADING_RATIO
        and 3 <= len(text) <= 110
        and not text.endswith((".", ",", ";"))
        and any(c.isalpha() for c in text)
    )


def _drop_running_lines(pages: list[dict]) -> None:
    """
    Remove headers/footers repeated across pages, keeping the first occurrence.

    Deliberately strict, since body text must not be lost: the line has to sit
    in the top or bottom margin, and be identical on many pages except for at
    most one number that advances with the page number.
    """
    def keys(line: dict, page: int) -> list[str]:
        text = line["text"].strip().lower()
        return [text] + [
            f"{text[:m.start()]}<page{int(m.group()) - page:+d}>{text[m.end():]}"
            for m in re.finditer(r"\d{1,4}", text)
        ]

    def in_margin(line: dict, height: float) -> bool:
        return line["bottom"] < height * _MARGIN or line["top"] > height * (1 - _MARGIN)

    counts = Counter()
    for entry in pages:
        counts.update({k for line in entry["lines"] if in_margin(line, entry["height"])
                       for k in keys(line, entry["page"])})
    threshold = max(_MIN_REPEAT_PAGES, 0.4 * len(pages))
    running   = {k for k, c in counts.items() if c >= threshold}

    seen: set[str] = set()
    for entry in pages:
        kept = []
        for line in entry["lines"]:
            matched = running.intersection(keys(line, entry["page"])) \
                if in_margin(line, entry["height"]) else set()
            if matched & seen:
                continue
            if matched:
                seen |= matched
                line["running"] = True           # often set larger, but not a heading
            kept.append(line)
        entry["lines"] = kept


def _ocr_page(pdf_path: Path, page_num: int) -> str:
    """Render a page with PyMuPDF and OCR it."""
    if ocr_unavailable_reason():
        return ""
    try:
        import fitz
        with fitz.open(str(pdf_path)) as doc:
            return ocr_image(doc[page_num - 1].get_pixmap(dpi=200).tobytes("png"))
    except Exception as e:
        _logger.warning("OCR of page %d failed: %s", page_num, e)
        return ""


def _page_list(pages: list[int]) -> str:
    shown = ", ".join(map(str, pages[:15]))
    return shown + (f" and {len(pages) - 15} more" if len(pages) > 15 else "")


# ── Unstructured fallback ─────────────────────────────────────────────

def _read_with_unstructured(pdf_path: Path, errors: list[str]) -> list[dict]:
    try:
        from unstructured.partition.pdf import partition_pdf
        elements = partition_pdf(filename=str(pdf_path), strategy="fast")
    except Exception as e:
        errors.append(f"Fallback extractor failed: {e}")
        return []
    return _group_elements(elements)


def _group_elements(elements) -> list[dict]:
    """Join Unstructured's per-paragraph elements into page texts."""
    pages: dict[int, list[str]] = {}
    for el in elements:
        text = " ".join(str(el).split())
        if not text:
            continue
        num = getattr(getattr(el, "metadata", None), "page_number", None) or 1
        is_title = type(el).__name__ == "Title" and len(text) <= 110
        pages.setdefault(num, []).append(f"## {text}" if is_title else text)
    return [{"page": n, "text": "\n\n".join(parts), "tables": []}
            for n, parts in sorted(pages.items())]


# ── Embedded images ───────────────────────────────────────────────────

def _extract_and_save_images(pdf_path: Path, source: str) -> int:
    """Save embedded images, replacing the source's previous ones."""
    import fitz

    total = 0
    with fitz.open(str(pdf_path)) as doc:
        per_page = [list(dict.fromkeys(i[0] for i in page.get_images(full=True))) for page in doc]
        usage    = Counter(xref for xrefs in per_page for xref in xrefs)
        # Logos and backgrounds: the same image on many pages.
        limit    = max(_MIN_REPEAT_PAGES, 0.2 * len(per_page))

        delete_images_for_source(source)
        seen = Counter()
        for num, xrefs in enumerate(per_page, start=1):
            images: list[bytes] = []
            for xref in xrefs:
                if usage[xref] >= limit:
                    continue
                try:
                    data = (doc.extract_image(xref) or {}).get("image")
                except Exception as e:
                    _logger.debug("Image %d of %s unreadable: %s", xref, source, e)
                    continue
                if not data:
                    continue
                digest = hashlib.sha256(data).digest()
                seen[digest] += 1
                if seen[digest] < _MIN_REPEAT_PAGES:
                    images.append(data)
            if images:
                total += len(save_images(source, num, images))
    return total
