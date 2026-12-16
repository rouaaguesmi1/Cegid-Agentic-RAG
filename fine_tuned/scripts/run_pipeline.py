"""
Pipeline Orchestrator — run_pipeline.py
=========================================
Runs all 10 phases of the restructured fine-tuning pipeline.

Usage:
  python scripts/run_pipeline.py                  # Run all phases (default version in config)
  python scripts/run_pipeline.py --version v2     # Run for specific dataset version
  python scripts/run_pipeline.py --phases 1 2 3  # Run specific phases only
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import yaml

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)

BANNER = """
╔══════════════════════════════════════════════════════════╗
║   CEGID RETAIL — RESTRUCTURED FINE-TUNING PIPELINE       ║
║   Qwen2.5-7B-Instruct  ×  QLoRA  ×  Unsloth             ║
╚══════════════════════════════════════════════════════════╝
"""


@dataclass
class Phase:
    number: int
    name: str
    script: str
    description: str
    requires: list[str]     # paths required to run
    produces: list[str]     # paths produced


def get_phases(version: str) -> list[Phase]:
    return [
        Phase(
            number=1,
            name="PDF Extraction",
            script="scripts/01_extract_pdfs.py",
            description="Extract text, tables, and images from source documents",
            requires=["data"],
            produces=["extracted/markdown", "extracted/metadata"],
        ),
        Phase(
            number=2,
            name="Cleaning & Deduplication",
            script="scripts/02_clean_and_deduplicate.py",
            description="Perform noise cleaning and document deduplication before chunking",
            requires=["extracted/markdown"],
            produces=["extracted/cleaned_markdown"],
        ),
        Phase(
            number=3,
            name="Semantic Chunking & VLM",
            script="scripts/03_semantic_chunking.py",
            description="Heading-aware semantic chunking and VLM/OCR image analysis",
            requires=["extracted/cleaned_markdown"],
            produces=["dataset/raw"],
        ),
        Phase(
            number=4,
            name="Metadata Engineering",
            script="scripts/04_metadata_engineering.py",
            description="Assign product/module/version metadata properties to chunks",
            requires=["dataset/raw"],
            produces=[f"dataset/{version}/raw_chunks.jsonl"],
        ),
        Phase(
            number=5,
            name="Synthetic Dataset Generation",
            script="scripts/05_generate_dataset.py",
            description="Generate high-quality Cegid QA pairs using modular prompt engine",
            requires=[f"dataset/{version}/raw_chunks.jsonl"],
            produces=[f"dataset/{version}/raw_synthetic_dataset.jsonl"],
        ),
        Phase(
            number=6,
            name="Quality Control",
            script="scripts/06_quality_control.py",
            description="Filter invalid pairs, run MinHash LSH, and partition train/val/test splits",
            requires=[f"dataset/{version}/raw_synthetic_dataset.jsonl"],
            produces=[f"dataset/{version}/train/train.jsonl"],
        ),
        Phase(
            number=7,
            name="Dataset Statistics & Lineage",
            script="scripts/07_dataset_stats.py",
            description="Execute token audit metrics and output dataset lineage summary",
            requires=[f"dataset/{version}/train/train.jsonl"],
            produces=[f"dataset/{version}/dataset_metadata.json"],
        ),
        Phase(
            number=8,
            name="Fine-Tuning (QLoRA)",
            script="scripts/08_fine_tune.py",
            description="Execute training using Unsloth framework and log checkpoints",
            requires=[f"dataset/{version}/train/train.jsonl"],
            produces=[f"models/{version}/lora"],
        ),
        Phase(
            number=9,
            name="Evaluation Pipeline",
            script="scripts/09_evaluate.py",
            description="Evaluate metrics across taxonomy subfolders and run error analysis",
            requires=[f"models/{version}/lora"],
            produces=["evaluation/reports/metrics_summary.json"],
        ),
        Phase(
            number=10,
            name="GGUF Export & Quantization",
            script="scripts/10_export_gguf.py",
            description="Merge weights and export Q8/Q6/Q5/Q4 quantizations",
            requires=[f"models/{version}/lora"],
            produces=[f"models/{version}/gguf"],
        ),
    ]


def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


def update_config_version(version: str) -> None:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    cfg = load_config()
    cfg.setdefault("pipeline", {})["version"] = version
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)


def check_phase_readiness(phase: Phase) -> tuple[bool, list[str]]:
    missing = []
    for req in phase.requires:
        req_path = ROOT / req
        if not req_path.exists():
            missing.append(req)
    return len(missing) == 0, missing


def run_phase(phase: Phase) -> bool:
    script_path = ROOT / phase.script
    if not script_path.exists():
        console.print(f"[red]Script not found: {script_path}[/red]")
        return False

    console.print(Panel(
        f"[bold cyan]Phase {phase.number}[/bold cyan] — {phase.name}\n"
        f"[dim]{phase.description}[/dim]",
        border_style="cyan",
    ))

    # Verify readiness
    ready, missing = check_phase_readiness(phase)
    if not ready:
        console.print(f"[red]Cannot run Phase {phase.number}: missing {missing}[/red]\n")
        return False

    # Dynamic import and execution
    spec = importlib.util.spec_from_file_location(f"phase_{phase.number}", script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    t0 = time.time()
    try:
        module.main()
        elapsed = time.time() - t0
        console.print(f"[bold green]Phase {phase.number} completed in {elapsed:.1f}s[/bold green]\n")
        return True
    except Exception as e:
        elapsed = time.time() - t0
        console.print(f"[red]Phase {phase.number} FAILED after {elapsed:.1f}s[/red]")
        console.print(f"[dim]{traceback.format_exc()}[/dim]\n")
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Restructured Cegid Pipeline Orchestrator")
    parser.add_argument("--version", type=str, help="Dataset version (e.g. v1, v2)")
    parser.add_argument("--phases", type=int, nargs="+", help="Specific phases to execute")
    args = parser.parse_args()

    console.print(BANNER, style="bold cyan")

    # Load version
    cfg = load_config()
    version = args.version or cfg.get("pipeline", {}).get("version", "v1")
    if args.version:
        update_config_version(version)

    phases = get_phases(version)
    
    # Filter selection
    if args.phases:
        selected = [p for p in phases if p.number in args.phases]
    else:
        selected = phases

    console.print(f"Target dataset version: [bold]{version}[/bold]")
    console.print(f"Running {len(selected)} phase(s).\n")

    results: dict[int, bool] = {}
    for phase in selected:
        success = run_phase(phase)
        results[phase.number] = success
        if not success:
            console.print("[red]Orchestration stopped due to phase failure.[/red]\n")
            break

    # Summary table
    table = Table(title="Pipeline Orchestration Summary", show_lines=True)
    table.add_column("Phase", style="cyan")
    table.add_column("Name")
    table.add_column("Status")
    
    for phase in selected:
        status = results.get(phase.number)
        if status is True:
            val = "[green][OK] Success[/green]"
        elif status is False:
            val = "[red]✗ Failed[/red]"
        else:
            val = "[dim]— Skipped[/dim]"
        table.add_row(f"Phase {phase.number}", phase.name, val)
        
    console.print(table)


if __name__ == "__main__":
    main()
