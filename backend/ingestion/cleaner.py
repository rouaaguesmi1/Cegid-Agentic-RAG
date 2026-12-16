"""
Text cleaning and normalization.

Paragraph breaks (blank lines) are meaningful to the chunker, so every rule
here works inside a single line and never consumes a newline by accident.
"""
from __future__ import annotations

import re
import unicodedata

# Control characters, zero-width characters and the replacement character.
_NOISE_CHARS   = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u200B-\u200D\u2060\uFEFF\uFFFD]")
_SPACES        = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
_PAGE_NUMBER   = re.compile(r"^[ ]*\d{1,4}[ ]*$", re.MULTILINE)
# \uF0xx are private-use glyphs that Word's Symbol/Wingdings bullets turn into.
_BULLET        = re.compile(r"^[ ]*(?:[•·▪▸◦‣⁃○●■□➢➤\uF0A7\uF0B7\uF0D8\uF0FC][ ]*)+", re.MULTILINE)
_DOT_LEADERS   = re.compile(r"(?:\.[ ]?){5,}")
_EDGE_SPACES   = re.compile(r"^[ ]+|[ ]+$", re.MULTILINE)


def clean_text(text: str) -> str:
    """Normalize text while preserving its line and paragraph structure."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFKC", text)
    text = _NOISE_CHARS.sub("", text)
    text = _SPACES.sub(" ", text)
    text = _PAGE_NUMBER.sub("", text)
    text = _BULLET.sub("- ", text)
    text = _DOT_LEADERS.sub(" ... ", text)      # table-of-contents leaders
    text = _SPACES.sub(" ", text)
    text = _EDGE_SPACES.sub("", text)
    text = _MULTI_NEWLINE.sub("\n\n", text)
    return text.strip()


def segment_paragraphs(text: str) -> list[str]:
    """Split text into paragraphs at blank lines. Short paragraphs are kept."""
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def segment_sentences(text: str) -> list[str]:
    """Naive sentence segmenter (handles EN + FR). Never drops text."""
    sentences = re.split(r"(?<=[.!?;:])\s+(?=[A-ZÀ-ÖØ-Þ\d\-«\"(])|\n+", text)
    return [s.strip() for s in sentences if s and s.strip()]
