"""
Structure-aware chunking.

Guarantees:
  - no chunk is longer than config.CHUNK_MAX characters;
  - no word of the input is dropped;
  - chunk ids are unique within a document and stable across runs.

Text is split on paragraphs first, then sentences, then words, and only cut
inside a word when that single word is longer than a chunk.
"""
from __future__ import annotations

import hashlib
import re

import config
from ingestion.cleaner import segment_paragraphs, segment_sentences

TABLE_SECTION = "[Table]"

_MAX_HEADING  = 120
_MD_HEADING   = re.compile(r"^#{1,6}\s+(\S.*)$")
# Needs two levels ("2.1 Title"): "1. Click Save" is usually a list step.
_NUM_HEADING  = re.compile(r"^\d+(?:\.\d+)+\.?\s+[A-ZÀ-ÖØ-Þ].{2,90}$")
_CAPS_HEADING = re.compile(r"^[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ\s'’&/\-]{5,60}:?$")
_TABLE_RULE   = re.compile(r"\|(?:\s*:?-{3,}:?\s*\|)+")


# ── Public API ────────────────────────────────────────────────────────

def adaptive_chunk(text: str, source: str, page: int, language: str,
                   section_title: str = "") -> list[dict]:
    """
    Chunk the text of one page. `section_title` is the section the page starts
    in (carried over from the previous page).
    """
    drafts: list[tuple[str, str]] = []           # (section, text)
    for heading, body in _sections(text, section_title):
        if not body:
            drafts.append((heading, heading))    # a bare heading is still content
            continue
        # Repeating the heading gives every chunk of a long section its topic.
        budget = config.CHUNK_MAX - (len(heading) + 1 if heading else 0)
        for part in _split_text(body, budget):
            drafts.append((heading, f"{heading}\n{part}" if heading else part))

    return [
        _make_chunk(t, source, page, language, section, f"text{i}")
        for i, (section, t) in enumerate(_merge_small(drafts))
    ]


def chunk_table(markdown: str, source: str, page: int, language: str,
                table_index: int = 0) -> list[dict]:
    """Chunk a markdown table by rows, repeating the header in every chunk."""
    rows = [row.strip() for row in markdown.split("\n") if row.strip()]
    header = ""
    if len(rows) >= 3 and _TABLE_RULE.fullmatch(rows[1]):
        header, rows = "\n".join(rows[:2]), rows[2:]
        if len(header) > config.CHUNK_MAX // 2:
            # Too wide to repeat: index it once, as an ordinary row.
            header, rows = "", [header.split("\n")[0], *rows]

    budget = config.CHUNK_MAX - (len(header) + 1 if header else 0)
    parts: list[str] = []
    for row in rows:
        for piece in _split_text(row, budget, overlap=0):
            if parts and len(parts[-1]) + 1 + len(piece) <= budget:
                parts[-1] += "\n" + piece
            else:
                parts.append(piece)

    return [
        _make_chunk(f"{header}\n{part}" if header else part,
                    source, page, language, TABLE_SECTION, f"table{table_index}.{i}")
        for i, part in enumerate(parts)
    ]


def heading_title(line: str) -> str:
    """Return the heading text if the line is a heading, else ''."""
    line = line.strip()
    m = _MD_HEADING.match(line)
    if m:
        title = m.group(1).strip()
        return title if len(title) <= _MAX_HEADING else ""
    if len(line) <= _MAX_HEADING and (_NUM_HEADING.match(line) or _CAPS_HEADING.match(line)):
        return line
    return ""


def last_section(text: str, default: str = "") -> str:
    """Title of the section still open at the end of `text`."""
    for line in reversed(text.split("\n")):
        title = heading_title(line)
        if title:
            return title
    return default


# ── Splitting ─────────────────────────────────────────────────────────

def _sections(text: str, initial: str) -> list[tuple[str, str]]:
    """Split page text into (heading, body). `initial` came from the previous page."""
    out: list[tuple[str, str]] = []
    heading, carried, body = initial, True, []

    def flush():
        joined = "\n".join(body).strip()
        if joined or (heading and not carried):
            out.append((heading, joined))

    for line in text.split("\n"):
        title = heading_title(line)
        if title:
            flush()
            heading, carried, body = title, False, []
        else:
            body.append(re.sub(r"^#{1,6}\s+", "", line))   # over-long heading: keep the text
    flush()
    return out


def _split_text(text: str, budget: int, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Split text into parts of at most `budget` characters, losing nothing."""
    text = text.strip()
    if len(text) <= budget:
        return [text] if text else []

    pieces: list[tuple[str, str]] = []            # (separator before, piece)
    for para in segment_paragraphs(text):
        if len(para) <= budget:
            pieces.append(("\n\n", para))
            continue
        sep = "\n\n"
        for sentence in segment_sentences(para):
            if len(sentence) <= budget:
                pieces.append((sep, sentence))
            else:
                for word in sentence.split():
                    for i in range(0, len(word), budget):
                        pieces.append((sep if i == 0 else "", word[i:i + budget]))
                    sep = " "
            sep = " "

    parts: list[str] = []
    current = ""
    for sep, piece in pieces:
        if not current:
            current = piece
        elif len(current) + len(sep) + len(piece) <= budget:
            current += sep + piece
        else:
            parts.append(current)
            tail = _tail(current, overlap)
            current = f"{tail} {piece}" if tail and len(tail) + 1 + len(piece) <= budget else piece
    if current:
        parts.append(current)
    return parts


def _tail(text: str, size: int) -> str:
    """Last `size` characters of text, starting at a word boundary."""
    if size <= 0 or len(text) <= size:
        return ""
    cut = text[-size:]
    space = re.search(r"\s", cut)
    return cut[space.end():].strip() if space else ""


def _merge_small(drafts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Join neighbours when either is below CHUNK_MIN and the result still fits."""
    merged: list[tuple[str, str]] = []
    for section, text in drafts:
        if merged:
            prev_section, prev = merged[-1]
            small = min(len(prev), len(text)) < config.CHUNK_MIN
            if small and len(prev) + 2 + len(text) <= config.CHUNK_MAX:
                merged[-1] = (prev_section or section, f"{prev}\n\n{text}")
                continue
        merged.append((section, text))
    return merged


def _make_chunk(text: str, source: str, page: int, language: str,
                section_title: str, ordinal: str) -> dict:
    key = "\x1f".join((source, str(page), ordinal, text))
    return {
        "id":   hashlib.sha256(key.encode("utf-8")).hexdigest()[:40],
        "text": text,
        "metadata": {
            "source":        source,
            "page":          page,
            "language":      language,
            "section_title": section_title,
        },
    }
