"""
Table extraction from PDF pages using pdfplumber.
Tables are rendered as markdown so their structure survives into the UI.
"""
from __future__ import annotations

import logging
from pathlib import Path

_logger = logging.getLogger(__name__)


def extract_page_tables(page, page_num: int) -> list[dict]:
    """
    Tables of one pdfplumber page:
      {"page", "table_index", "markdown", "raw", "bbox"}

    Boxes drawn around ordinary text are detected as tables too. They are
    skipped (fewer than 2 filled rows or columns) and stay in the page text.
    """
    out = []
    for found in page.find_tables():
        raw  = found.extract()
        rows = _filled_rows(raw)
        if not rows:
            continue
        out.append({
            "page":        page_num,
            "table_index": len(out),
            "markdown":    _table_to_markdown(rows),
            "raw":         raw,
            "bbox":        found.bbox,
        })
    return out


def extract_pymupdf_tables(page, page_num: int) -> list[dict]:
    """extract_page_tables for a PyMuPDF page; same output and filtering."""
    if not _may_hold_table(page):
        return []
    words = page.get_text("words", sort=True)      # keeps "a_b" whole, unlike Table.extract()
    out = []
    for found in page.find_tables().tables:
        raw = _cell_texts(found, words)
        rows = _filled_rows(raw)
        if rows:
            out.append({
                "page":        page_num,
                "table_index": len(out),
                "markdown":    _table_to_markdown(rows),
                "raw":         raw,
                "bbox":        tuple(found.bbox),
            })
    return out


def _cell_texts(table, words: list[tuple]) -> list[list]:
    """Cell texts from the page's words; each word lands in one cell only."""
    seen: set[tuple] = set()
    used: set[int] = set()
    rows = []
    for row in table.rows:
        texts = []
        for cell in row.cells:
            key = tuple(round(v, 1) for v in cell) if cell else None
            if key is None or key in seen:
                texts.append(None)
                continue
            seen.add(key)
            x0, y0, x1, y1 = cell
            inside = [i for i, w in enumerate(words) if i not in used
                      and x0 <= (w[0] + w[2]) / 2 <= x1 and y0 <= (w[1] + w[3]) / 2 <= y1]
            used.update(inside)
            texts.append(" ".join(words[i][4] for i in inside))
        rows.append(texts)
    return rows


def _may_hold_table(page) -> bool:
    """
    Cheap exact pre-check for find_tables (the "lines" strategy, ~100x slower).

    A kept table has at least 2 rows and 2 columns, so at least 3 distinct
    horizontal and 3 distinct vertical ruling positions. Pages without them
    cannot produce a table that _filled_rows keeps.
    """
    ys, xs = set(), set()
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            kind = item[0]
            if kind == "l":
                p, q = item[1], item[2]
                if abs(p.y - q.y) < 1:
                    ys.add(round(p.y))
                elif abs(p.x - q.x) < 1:
                    xs.add(round(p.x))
            elif kind in ("re", "qu"):
                r = item[1].rect if kind == "qu" else item[1]
                ys.update((round(r.y0), round(r.y1)))
                xs.update((round(r.x0), round(r.x1)))
            if len(ys) >= 3 and len(xs) >= 3:
                return True
    return False


def _filled_rows(raw: list[list]) -> list[list] | None:
    """Rows and columns that hold text, or None for a box around ordinary text."""
    rows = [r for r in raw if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        return None
    filled = [i for i in range(max(map(len, rows)))
              if any(i < len(r) and (r[i] or "").strip() for r in rows)]
    if len(filled) < 2:
        return None
    return [[r[i] if i < len(r) else "" for i in filled] for r in rows]


def extract_tables_from_pdf(pdf_path: str | Path) -> list[dict]:
    """All tables of a PDF. A page that fails is logged and skipped."""
    import pdfplumber
    results: list[dict] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            try:
                results.extend(extract_page_tables(page, page_num))
            except Exception as e:
                _logger.warning("Table extraction failed for %s p.%d: %s", pdf_path, page_num, e)
            finally:
                page.close()
    return results


def _table_to_markdown(table: list[list]) -> str:
    """Convert a list-of-lists table to markdown."""
    rows = []
    for i, row in enumerate(table):
        cells = [" ".join(str(c or "").split()).replace("|", "\\|") for c in row]
        rows.append("| " + " | ".join(cells) + " |")
        if i == 0:
            rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(rows)
