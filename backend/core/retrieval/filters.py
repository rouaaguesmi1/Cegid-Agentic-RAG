"""Evaluate the subset of Chroma `where` filters this application uses."""
from __future__ import annotations

from typing import Optional


def matches(metadata: dict, where: Optional[dict]) -> bool:
    """
    Filters carry access control, so anything unrecognised raises instead of
    being ignored.
    """
    for key, cond in (where or {}).items():
        if key.startswith("$"):
            raise ValueError(f"Unsupported filter operator: {key}")
        value = metadata.get(key)
        if not isinstance(cond, dict):
            if value != cond:
                return False
            continue
        for op, operand in cond.items():
            if op == "$eq":
                ok = value == operand
            elif op == "$in":
                ok = value in operand
            else:
                raise ValueError(f"Unsupported filter operator: {op}")
            if not ok:
                return False
    return True
