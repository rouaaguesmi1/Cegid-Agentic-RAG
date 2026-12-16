#!/usr/bin/env python
"""
EDA — Exploratory Data Analysis (ADVANCED VERSION)
===================================================

Upgrades:
- Deep statistical profiling
- Extended visualization suite
- Distribution + correlation analysis
- Dataset quality diagnostics
- Retrieval-ready insights (RAG-focused)
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from rich.console import Console

# ─────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console()

OUT_DIR = ROOT / "evaluation" / "reports" / "figures"
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ─────────────────────────────────────────────────────────────
# LOADING
# ─────────────────────────────────────────────────────────────

def load_jsonl(path: Path):
    records = []
    if not path.exists():
        return records

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                records.append(json.loads(line))
            except Exception:
                pass
    return records


def load_all():
    train = load_jsonl(ROOT / "dataset/1.0.0/train/train.jsonl")
    val   = load_jsonl(ROOT / "dataset/1.0.0/validation/validation.jsonl")
    test  = load_jsonl(ROOT / "dataset/1.0.0/test/test.jsonl")
    return train, val, test


def load_chunks():
    chunks = []
    for f in (ROOT / "dataset/cleaned").glob("*_enriched.jsonl"):
        chunks.extend(load_jsonl(f))
    return chunks


# ─────────────────────────────────────────────────────────────
# FEATURES
# ─────────────────────────────────────────────────────────────

def get_user_text(r): return next((m["content"] for m in r.get("messages", []) if m["role"] == "user"), "")
def get_assistant_text(r): return next((m["content"] for m in r.get("messages", []) if m["role"] == "assistant"), "")

def tokens(x): return max(1, len(x) // 4)


# ─────────────────────────────────────────────────────────────
# STATS ENGINE
# ─────────────────────────────────────────────────────────────

def compute_stats(train, val, test, chunks):
    all_recs = train + val + test

    stats = {
        "train_size": len(train),
        "val_size": len(val),
        "test_size": len(test),
        "chunk_size": len(chunks),
        "instruction_types": len(set(r.get("type") for r in all_recs)),
        "modules": len(set(c.get("module") for c in chunks if c.get("module"))),
    }

    train_tokens = [tokens(get_user_text(r)) for r in train]
    out_tokens   = [tokens(get_assistant_text(r)) for r in train]

    stats.update({
        "avg_instruction_tokens": np.mean(train_tokens) if train_tokens else 0,
        "avg_output_tokens": np.mean(out_tokens) if out_tokens else 0,
        "avg_total_tokens": np.mean([a+b for a,b in zip(train_tokens, out_tokens)]) if train_tokens else 0,
    })

    return stats


# ─────────────────────────────────────────────────────────────
# PLOTS UTIL
# ─────────────────────────────────────────────────────────────

def save(name):
    path = OUT_DIR / f"{name}.png"
    plt.savefig(path, dpi=160, bbox_inches="tight")
    plt.close()
    console.print(f"[green]Saved[/green] {path.name}")


# ─────────────────────────────────────────────────────────────
# 1. DATASET DISTRIBUTION
# ─────────────────────────────────────────────────────────────

def plot_dataset_split(train, val, test):
    plt.figure(figsize=(6, 6))
    plt.pie(
        [len(train), len(val), len(test)],
        labels=["train", "val", "test"],
        autopct="%1.1f%%"
    )
    plt.title("Dataset Split")
    save("01_split")


# ─────────────────────────────────────────────────────────────
# 2. TOKEN DISTRIBUTIONS (RICH)
# ─────────────────────────────────────────────────────────────

def plot_token_distributions(train):
    instr = [tokens(get_user_text(r)) for r in train]
    out   = [tokens(get_assistant_text(r)) for r in train]
    total = [i+o for i,o in zip(instr, out)]

    fig, ax = plt.subplots(1, 3, figsize=(15, 4))

    ax[0].hist(instr, bins=40, color="steelblue")
    ax[0].set_title("Instruction Tokens")

    ax[1].hist(out, bins=40, color="orange")
    ax[1].set_title("Output Tokens")

    ax[2].hist(total, bins=40, color="green")
    ax[2].set_title("Total Tokens")

    save("02_tokens")


# ─────────────────────────────────────────────────────────────
# 3. TYPE DISTRIBUTION + ENTROPY
# ─────────────────────────────────────────────────────────────

def plot_types(train):
    c = Counter(r.get("type", "unknown") for r in train)

    plt.figure(figsize=(10,4))
    plt.bar(c.keys(), c.values(), color="purple")
    plt.xticks(rotation=30)
    plt.title("Instruction Types")
    save("03_types")


def compute_entropy(counter):
    total = sum(counter.values())
    probs = [v/total for v in counter.values()]
    return -sum(p*np.log2(p) for p in probs if p > 0)


# ─────────────────────────────────────────────────────────────
# 4. LENGTH VARIABILITY (BOXPLOT)
# ─────────────────────────────────────────────────────────────

def plot_boxplots(train):
    data = defaultdict(list)

    for r in train:
        t = r.get("type", "unknown")
        data[t].append(len(get_assistant_text(r).split()))

    plt.figure(figsize=(12,5))
    plt.boxplot(data.values(), labels=data.keys(), patch_artist=True)
    plt.title("Output Length Variability by Type")
    plt.xticks(rotation=30)
    save("04_boxplot")


# ─────────────────────────────────────────────────────────────
# 5. CORRELATION: INPUT vs OUTPUT SIZE
# ─────────────────────────────────────────────────────────────

def plot_correlation(train):
    x = [tokens(get_user_text(r)) for r in train]
    y = [tokens(get_assistant_text(r)) for r in train]

    plt.figure(figsize=(6,6))
    plt.scatter(x, y, alpha=0.4)
    plt.xlabel("Input Tokens")
    plt.ylabel("Output Tokens")
    plt.title("Input vs Output Length Correlation")

    save("05_correlation")


# ─────────────────────────────────────────────────────────────
# 6. CHUNK ANALYSIS
# ─────────────────────────────────────────────────────────────

def plot_chunks(chunks):
    if not chunks:
        return

    sizes = [c.get("token_count", tokens(c.get("content",""))) for c in chunks]

    plt.figure(figsize=(10,4))
    plt.hist(sizes, bins=50, color="teal")
    plt.title("Chunk Size Distribution")
    save("06_chunks")


# ─────────────────────────────────────────────────────────────
# 7. MODULE COVERAGE
# ─────────────────────────────────────────────────────────────

def plot_modules(chunks):
    if not chunks:
        return

    c = Counter(c.get("module","unknown") for c in chunks)

    plt.figure(figsize=(10,4))
    plt.bar(c.keys(), c.values(), color="tomato")
    plt.xticks(rotation=30)
    plt.title("Module Coverage")
    save("07_modules")


# ─────────────────────────────────────────────────────────────
# 8. COVERAGE INSIGHTS
# ─────────────────────────────────────────────────────────────

def coverage(chunks):
    if not chunks:
        return

    img = sum(1 for c in chunks if c.get("has_images"))
    tbl = sum(1 for c in chunks if c.get("has_tables"))
    txt = len(chunks) - img - tbl

    plt.figure(figsize=(6,6))
    plt.pie([txt, img, tbl], labels=["text", "images", "tables"], autopct="%1.1f%%")
    plt.title("Content Coverage")

    save("08_coverage")


# ─────────────────────────────────────────────────────────────
# 9. SUMMARY DASHBOARD (GLOBAL VIEW)
# ─────────────────────────────────────────────────────────────

def summary(stats):
    fig = plt.figure(figsize=(12,6))
    fig.suptitle("EDA SUMMARY", fontsize=16)

    keys = list(stats.keys())
    vals = list(stats.values())

    plt.bar(keys, vals, color="slateblue")
    plt.xticks(rotation=30)

    save("09_summary")


# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────

def main():
    console.print("\n[bold cyan]ADVANCED EDA START[/bold cyan]\n")

    t0 = time.time()

    train, val, test = load_all()
    chunks = load_chunks()

    stats = compute_stats(train, val, test, chunks)

    console.print(f"Train: {len(train)} | Val: {len(val)} | Test: {len(test)} | Chunks: {len(chunks)}")

    # ── EXECUTE ALL ANALYSIS ──
    plot_dataset_split(train, val, test)
    plot_token_distributions(train)
    plot_types(train)
    plot_boxplots(train)
    plot_correlation(train)
    plot_chunks(chunks)
    plot_modules(chunks)
    coverage(chunks)
    summary(stats)

    console.print(f"\n[bold green]EDA COMPLETE in {time.time()-t0:.2f}s[/bold green]")
    console.print(f"Output → {OUT_DIR}\n")


if __name__ == "__main__":
    main()