"""
Image store — extract, persist and query images from ingested PDFs.

Storage layout:
    data/images/<source_stem>/p<page>_i<idx>.png
Metadata:
    data/images_meta.json  →  [{id, source, page, path, width, height}, ...]
"""
from __future__ import annotations

import logging
import shutil
import threading
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image

import config
from core.files.json_store import load_list, save_list
from core.files.paths import UnsafeFilename, inside

_logger = logging.getLogger(__name__)
_LOCK = threading.Lock()


# ── Metadata helpers ──────────────────────────────────────────────────

def _load_meta() -> list[dict]:
    with _LOCK:
        return load_list(config.IMAGES_META)


def _source_dir(source: str) -> Path:
    """Image directory of a source: always a direct child of IMAGES_DIR."""
    path = inside(config.IMAGES_DIR, config.IMAGES_DIR / Path(source).stem)
    if path.parent != config.IMAGES_DIR.resolve():
        raise UnsafeFilename("Invalid image source")
    return path


# ── Public API ────────────────────────────────────────────────────────

def save_images(source: str, page: int, img_bytes_list: list[bytes]) -> list[dict]:
    """
    Persist a list of raw image byte buffers extracted from *source* at *page*.
    Returns list of metadata dicts for the saved images.
    """
    dest_dir = _source_dir(source)
    dest_dir.mkdir(parents=True, exist_ok=True)

    saved: list[dict] = []
    for idx, raw in enumerate(img_bytes_list):
        if not raw or len(raw) < 100:          # skip tiny/empty blobs
            continue
        try:
            img = Image.open(BytesIO(raw))
            w, h = img.size
            if w < 10 or h < 10:               # skip pixel-dust
                continue
            img_id = str(uuid.uuid4())
            # Unique names: re-ingesting must not overwrite the previous version.
            fname  = f"p{page}_i{idx}_{img_id[:8]}.png"
            out    = dest_dir / fname
            img.save(str(out), format="PNG")
            saved.append({
                "id":     img_id,
                "source": source,
                "page":   page,
                "path":   str(out.relative_to(config.DATA_DIR.resolve())),
                "width":  w,
                "height": h,
            })
        except Exception as exc:
            _logger.warning("Could not save image p%d i%d from %s: %s", page, idx, source, exc)

    if saved:
        with _LOCK:
            save_list(config.IMAGES_META, load_list(config.IMAGES_META) + saved)

    return saved


def get_images_for_source(source: str) -> list[dict]:
    """Return all image metadata for a given source PDF."""
    return [m for m in _load_meta() if m["source"] == source]


def get_images_for_pages(source: str, pages: list[int]) -> list[dict]:
    """Return image metadata for specific pages of a source PDF."""
    page_set = set(pages)
    return [m for m in _load_meta() if m["source"] == source and m["page"] in page_set]


def delete_images(image_ids: set[str]) -> int:
    """Remove specific images, files and metadata. Returns count deleted."""
    if not image_ids:
        return 0
    with _LOCK:
        meta = load_list(config.IMAGES_META)
        gone = [m for m in meta if m["id"] in image_ids]
        kept = [m for m in meta if m["id"] not in image_ids]
        save_list(config.IMAGES_META, kept)
    # Older versions reused file names, so a kept record may share the file.
    in_use = {m["path"] for m in kept}
    for m in gone:
        if m["path"] not in in_use:
            try:
                inside(config.IMAGES_DIR, config.DATA_DIR / m["path"]).unlink(missing_ok=True)
            except (OSError, UnsafeFilename) as exc:
                _logger.warning("Could not delete image %s: %s", m["id"], exc)
    return len(gone)


def delete_images_for_source(source: str) -> int:
    """Remove all images + metadata belonging to *source*. Returns count deleted."""
    removed = delete_images({m["id"] for m in get_images_for_source(source)})
    shutil.rmtree(_source_dir(source), ignore_errors=True)
    return removed


def get_image(image_id: str) -> Optional[dict]:
    return next((m for m in _load_meta() if m["id"] == image_id), None)


def get_image_path(image_id: str) -> Optional[Path]:
    """Resolve an image_id to its absolute path on disk."""
    record = get_image(image_id)
    if not record:
        return None
    return inside(config.IMAGES_DIR, config.DATA_DIR / record["path"])
