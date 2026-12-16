"""Atomic JSON persistence. Callers hold their own lock around load and save."""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path


def load_list(path: Path) -> list[dict]:
    # A corrupt file must fail loudly: treating it as empty would let the next
    # save erase every record, including who owns each document.
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_list(path: Path, records: list[dict]) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:     # sync clients and antivirus hold files briefly
                if attempt == 4:
                    raise
                time.sleep(0.05 * 2 ** attempt)
    finally:
        tmp.unlink(missing_ok=True)
