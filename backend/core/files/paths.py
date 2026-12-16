"""The only place where a client-supplied filename becomes a path."""
from __future__ import annotations

import unicodedata
from pathlib import Path

import config

_FORBIDDEN = set('<>:"/\\|?*')      # separators, drive and NTFS stream colons, wildcards
_RESERVED = {"con", "prn", "aux", "nul", "conin$", "conout$",
             *(f"com{i}" for i in "0123456789¹²³"), *(f"lpt{i}" for i in "0123456789¹²³")}


class UnsafeFilename(ValueError):
    """The name is not a plain PDF filename."""


def safe_pdf_name(name: str | None) -> str:
    """Return `name` unchanged if it is a plain PDF filename, else raise."""
    if (
        not name
        or len(name) > 200
        or name != name.strip()
        or name.startswith(".")
        or not name.lower().endswith(".pdf")
        or any(c in _FORBIDDEN or unicodedata.category(c) in ("Cc", "Cs") for c in name)
        or name.split(".", 1)[0].strip().lower() in _RESERVED
    ):
        raise UnsafeFilename("Invalid filename: a plain .pdf name is required")
    return name


def inside(base: Path, path: Path) -> Path:
    """Resolve `path` and require it to be strictly inside `base`."""
    base, path = base.resolve(), path.resolve()
    if base not in path.parents:
        raise UnsafeFilename("Path is outside its storage directory")
    return path


def upload_path(name: str) -> Path:
    return inside(config.UPLOAD_DIR, config.UPLOAD_DIR / safe_pdf_name(name))


def name_key(name: str) -> str:
    """Names with the same key are the same file on Windows and macOS."""
    return unicodedata.normalize("NFC", name).casefold()
