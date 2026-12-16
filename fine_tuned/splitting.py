"""Document-level train/validation/test split."""
from __future__ import annotations

import random
import re


def source_document(record: dict) -> str:
    """
    Key of the document a record was generated from.

    Falls back to the chunk id, which still keeps questions about one chunk together.
    """
    name = (record.get("metadata") or {}).get("source_file") or ""
    name = re.split(r"[\\/]", name)[-1].strip().lower()
    return name or f"chunk:{record.get('source_chunk_id', '')}"


def split_by_document(
    records: list[dict], train_ratio: float = 0.85, val_ratio: float = 0.10, seed: int = 42
) -> tuple[list[dict], list[dict], list[dict]]:
    """
    Split so that no source document appears in more than one split.

    Splitting record by record puts questions about the same chunk in both train
    and test, which measures memorisation. Documents differ in size, so the final
    ratios are approximate: each document, largest first, goes to the split that
    is furthest below its target.
    """
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(source_document(r), []).append(r)

    rng = random.Random(seed)
    ordered = list(groups.values())
    rng.shuffle(ordered)
    ordered.sort(key=len, reverse=True)

    ratios = (train_ratio, val_ratio, max(0.0, 1 - train_ratio - val_ratio))
    targets = [r * len(records) for r in ratios]
    splits: tuple[list[dict], list[dict], list[dict]] = ([], [], [])
    for group in ordered:
        fill = [
            (len(s) + len(group)) / t if t else float("inf")
            for s, t in zip(splits, targets)
        ]
        splits[fill.index(min(fill))].extend(group)
    for s in splits:
        rng.shuffle(s)
    return splits
