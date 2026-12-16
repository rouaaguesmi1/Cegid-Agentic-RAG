"""
OCR for images and scanned pages, using pytesseract (Tesseract engine).
"""
from __future__ import annotations

import io
import logging
from functools import lru_cache
from pathlib import Path

_logger = logging.getLogger(__name__)


def _find_tesseract() -> str | None:
    """TESSERACT_CMD, else PATH, else the usual Windows install folders."""
    import os
    import shutil
    candidates = [os.getenv("TESSERACT_CMD"), shutil.which("tesseract")]
    for root in (os.getenv("LOCALAPPDATA"), os.getenv("ProgramFiles"), os.getenv("ProgramFiles(x86)")):
        if root:
            candidates.append(str(Path(root) / ("Programs" if root == os.getenv("LOCALAPPDATA") else "")
                                   / "Tesseract-OCR" / "tesseract.exe"))
    return next((c for c in candidates if c and Path(c).is_file()), None)


@lru_cache(maxsize=1)
def ocr_unavailable_reason() -> str:
    """Empty string when OCR works, else why it does not. Logged only once."""
    try:
        import pytesseract
        found = _find_tesseract()
        if found:
            pytesseract.pytesseract.tesseract_cmd = found
        pytesseract.get_tesseract_version()
        return ""
    except Exception as e:
        reason = f"OCR unavailable ({type(e).__name__}): install Tesseract to read scanned pages"
        _logger.warning(reason)
        return reason


@lru_cache(maxsize=4)
def _languages(wanted: str) -> str:
    """Restrict the requested languages to the installed packs."""
    import pytesseract
    installed = set(pytesseract.get_languages(config=""))
    usable = [lang for lang in wanted.split("+") if lang in installed] or ["eng"]
    if "+".join(usable) != wanted:
        _logger.warning("Tesseract language packs missing: wanted %s, using %s", wanted, usable)
    return "+".join(usable)


def ocr_image(image_bytes: bytes, lang: str = "eng+fra") -> str:
    """Run OCR on raw image bytes. Returns '' when OCR is unavailable or fails."""
    if ocr_unavailable_reason():
        return ""
    try:
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes))
        return pytesseract.image_to_string(img, lang=_languages(lang)).strip()
    except Exception as e:
        _logger.warning("OCR failed: %s", e)
        return ""


def ocr_image_file(path: str | Path, lang: str = "eng+fra") -> str:
    return ocr_image(Path(path).read_bytes(), lang)
