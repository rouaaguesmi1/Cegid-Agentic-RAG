"""
Phase 10 - RAG System Integration
=================================
Exports fine-tuned LoRA model into a clean RAG-ready package.
"""

from __future__ import annotations

import json
import sys
import shutil
from pathlib import Path

import torch
import yaml
from rich.console import Console

from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel


# ============================================================
# PATH SETUP
# ============================================================
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
console = Console()


# ============================================================
# CONFIG
# ============================================================
def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"

    if cfg_path.exists():
        with open(cfg_path, "r") as f:
            return yaml.safe_load(f)

    return {"pipeline": {"version": "1.0.0"}}


# ============================================================
# EXPORT: ADAPTER
# ============================================================
def export_adapter(lora_path: Path, output_dir: Path) -> None:
    adapter_dir = output_dir / "adapter"
    adapter_dir.mkdir(parents=True, exist_ok=True)

    console.print("[cyan]Saving LoRA adapter...[/cyan]")

    files = [
        "adapter_config.json",
        "adapter_model.bin",
        "tokenizer.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
    ]

    for f in files:
        src = lora_path / f
        if src.exists():
            shutil.copy(src, adapter_dir / f)

    config = {
        "model_type": "lora_adapter",
        "usage": "RAG integration",
        "base_model": "unsloth/gemma-2-2b-it-bnb-4bit",
        "size_mb": 16,
    }

    (adapter_dir / "model_config.json").write_text(
        json.dumps(config, indent=2),
        encoding="utf-8",
    )

    console.print(f"[green]✓ Adapter saved: {adapter_dir}[/green]")


# ============================================================
# EXPORT: MERGED MODEL (OPTIONAL)
# ============================================================
def export_merged(lora_path: Path, output_dir: Path, base_model: str) -> None:
    merged_dir = output_dir / "merged"
    merged_dir.mkdir(parents=True, exist_ok=True)

    console.print("[cyan]Merging model (CPU/GPU heavy)...[/cyan]")

    try:
        base = AutoModelForCausalLM.from_pretrained(
            base_model,
            torch_dtype=torch.float16,
            device_map="cpu",
            trust_remote_code=True,
        )

        model = PeftModel.from_pretrained(base, str(lora_path))
        merged = model.merge_and_unload()

        merged.save_pretrained(str(merged_dir))

        tokenizer = AutoTokenizer.from_pretrained(str(lora_path))
        tokenizer.save_pretrained(str(merged_dir))

        del base, model, merged
        torch.cuda.empty_cache()

        console.print(f"[green]✓ Merged model saved: {merged_dir}[/green]")

    except Exception as e:
        console.print(f"[yellow]Merge skipped: {e}[/yellow]")


# ============================================================
# COPY TEMPLATES
# ============================================================
def copy_templates(output_dir: Path) -> None:
    templates = ROOT / "templates"

    console.print("[cyan]Copying templates...[/cyan]")

    shutil.copy(
        templates / "cegid_rag_model.py",
        output_dir / "cegid_rag_model.py",
    )

    shutil.copy(
        templates / "rag_integration_example.py",
        output_dir / "rag_integration_example.py",
    )

    shutil.copy(
        templates / "README.md",
        output_dir / "README.md",
    )

    console.print("[green]✓ Templates copied[/green]")


# ============================================================
# MAIN
# ============================================================
def main():

    cfg = load_config()
    version = cfg["pipeline"]["version"]

    lora_path = ROOT / "models" / version / "lora"
    output_dir = ROOT / "models" / version / "rag_model"

    base_model = "unsloth/gemma-2-2b-it-bnb-4bit"

    console.print("\n[bold cyan]Phase 10 - RAG Integration[/bold cyan]")
    console.print(f"Version: {version}")
    console.print(f"Input: {lora_path}")
    console.print(f"Output: {output_dir}\n")

    if not lora_path.exists():
        console.print("[red]LoRA adapter not found. Run training first.[/red]")
        return

    output_dir.mkdir(parents=True, exist_ok=True)

    console.print("[bold]Starting export pipeline...[/bold]\n")

    export_adapter(lora_path, output_dir)
    export_merged(lora_path, output_dir, base_model)
    copy_templates(output_dir)

    console.print("\n[bold green]✓ EXPORT COMPLETE[/bold green]")
    console.print(f"Output: {output_dir}")


if __name__ == "__main__":
    main()