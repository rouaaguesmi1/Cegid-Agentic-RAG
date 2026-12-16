"""
Phase 8 — QLoRA Fine-Tuning with Versioned Datasets
===================================================
Loads train/validation data from versioned directories and trains a 4-bit
Gemma 2 model with LoRA using the standard HuggingFace + PEFT stack.

Hardware target: NVIDIA RTX 3050 Ti (4GB VRAM)
Strategy: 4-bit base model + max_seq_length=512 + batch=1 + grad_accum=8
Model: unsloth/gemma-2-2b-it-bnb-4bit (pre-quantized, no HF gating)
"""

from __future__ import annotations

import gc
import json
import logging
import os
import sys
import warnings
from pathlib import Path

import yaml
from rich.console import Console

# Avoid torch compile / inductor issues on Windows (triton-windows mismatch).
os.environ.setdefault("TORCHDYNAMO_DISABLE", "1")
os.environ.setdefault("TORCH_COMPILE_DISABLE", "1")

warnings.filterwarnings("ignore", category=UserWarning)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ── Training Constants (tuned for 4GB VRAM) ───────────────────────────────────
MODEL_NAME       = "unsloth/gemma-2-2b-it-bnb-4bit"
MAX_SEQ_LENGTH   = 512
BATCH_SIZE       = 1
GRAD_ACCUM_STEPS = 8
WARMUP_STEPS     = 5
MAX_STEPS        = 200
LEARNING_RATE    = 2e-4
LORA_R           = 8
LORA_ALPHA       = 16
LORA_DROPOUT     = 0.1
RANDOM_STATE     = 3407
USE_PACKING      = False
MAX_GRAD_NORM    = 0.3
OPTIMIZER        = "adamw_8bit"
SCHEDULER_TYPE   = "linear"
LORA_TARGETS     = [
    "q_proj", "k_proj", "v_proj", "o_proj",
    "gate_proj", "up_proj", "down_proj",
]


def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path) as f:
            return yaml.safe_load(f)
    return {}


def format_record(record: dict) -> str:
    """Convert instruction/response QA pair into Gemma chat format."""
    instruction = record.get("instruction", "").strip()
    response = record.get("response", "").strip()
    return (
        f"<start_of_turn>user\n{instruction}<end_of_turn>\n"
        f"<start_of_turn>model\n{response}<end_of_turn>"
    )


def load_jsonl(path: Path) -> list[dict]:
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


def load_model_and_tokenizer():
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer

    console.print(f"\nLoading [bold]{MODEL_NAME}[/bold] in 4-bit mode...")
    console.print("  [dim]First run downloads ~1.5 GB — may take several minutes.[/dim]")

    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        MODEL_NAME,
        device_map="auto",
        torch_dtype=torch.float16,
        attn_implementation="eager",
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model)
    model.gradient_checkpointing_enable()

    lora_config = LoraConfig(
        r=LORA_R,
        lora_alpha=LORA_ALPHA,
        target_modules=LORA_TARGETS,
        lora_dropout=LORA_DROPOUT,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_config)
    return model, tokenizer


def main() -> None:
    cfg = load_config()
    version = cfg.get("pipeline", {}).get("version", "v1")

    v_dataset_dir = ROOT / "dataset" / version
    train_path = v_dataset_dir / "train" / "train.jsonl"
    val_path = v_dataset_dir / "validation" / "validation.jsonl"

    console.print("\n[bold cyan]Phase 8 — Fine-Tuning Pipeline (Gemma 2)[/bold cyan]")
    console.print(f"Active Version: [bold]{version}[/bold]")
    console.print(f"Loading Train Dataset:      [dim]{train_path}[/dim]")
    console.print(f"Loading Validation Dataset: [dim]{val_path}[/dim]\n")

    if not train_path.exists():
        console.print(f"[yellow]Train dataset not found at {train_path}. Run Phase 6 first.[/yellow]")
        return

    import torch
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    console.print(f"Training hardware target: [bold green]{device.upper()}[/bold green]")

    if device == "cpu":
        console.print("[red]No GPU detected. Fine-tuning on CPU is not practical. Aborting.[/red]")
        return

    if torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
        console.print(f"GPU: [bold]{gpu_name}[/bold] ({vram_gb:.1f} GB VRAM)")

    torch.cuda.empty_cache()
    gc.collect()

    try:
        model, tokenizer = load_model_and_tokenizer()

        if torch.cuda.is_available():
            allocated = torch.cuda.memory_allocated() / 1024**3
            reserved = torch.cuda.memory_reserved() / 1024**3
            console.print(
                f"[dim]GPU memory after model load: "
                f"{allocated:.2f} GB allocated, {reserved:.2f} GB reserved[/dim]"
            )

        console.print("Formatting dataset into Gemma chat format...")
        train_records = load_jsonl(train_path)
        val_records = load_jsonl(val_path)

        if len(train_records) == 0:
            console.print("[red]No training records found![/red]")
            return

        if len(val_records) == 0:
            console.print(
                "[yellow]No validation records found. "
                "Creating validation split from training...[/yellow]"
            )
            split_idx = int(len(train_records) * 0.9)
            val_records = train_records[split_idx:]
            train_records = train_records[:split_idx]

        max_train_samples = 1000
        max_val_samples = 200

        if len(train_records) > max_train_samples:
            console.print(
                f"[yellow]Truncating training set from {len(train_records)} "
                f"to {max_train_samples} samples[/yellow]"
            )
            train_records = train_records[:max_train_samples]

        if len(val_records) > max_val_samples:
            console.print(
                f"[yellow]Truncating validation set from {len(val_records)} "
                f"to {max_val_samples} samples[/yellow]"
            )
            val_records = val_records[:max_val_samples]

        train_dataset = Dataset.from_list([{"text": format_record(r)} for r in train_records])
        val_dataset = Dataset.from_list([{"text": format_record(r)} for r in val_records])

        console.print(f"  Train: [bold]{len(train_dataset)}[/bold] records")
        console.print(f"  Val:   [bold]{len(val_dataset)}[/bold] records")

        output_dir = ROOT / "models" / version / "checkpoints"
        output_dir.mkdir(parents=True, exist_ok=True)

        use_bf16 = torch.cuda.is_bf16_supported()
        logging_steps = max(1, min(10, MAX_STEPS // 20))
        eval_steps = max(10, min(50, MAX_STEPS // 10))
        save_steps = max(50, min(200, MAX_STEPS // 4))

        training_args = SFTConfig(
            output_dir=str(output_dir),
            per_device_train_batch_size=BATCH_SIZE,
            gradient_accumulation_steps=GRAD_ACCUM_STEPS,
            warmup_steps=WARMUP_STEPS,
            max_steps=MAX_STEPS,
            learning_rate=LEARNING_RATE,
            fp16=not use_bf16,
            bf16=use_bf16,
            logging_steps=logging_steps,
            eval_strategy="steps",
            eval_steps=eval_steps,
            save_steps=save_steps,
            save_total_limit=1,
            optim=OPTIMIZER,
            weight_decay=0.01,
            lr_scheduler_type=SCHEDULER_TYPE,
            max_grad_norm=MAX_GRAD_NORM,
            seed=RANDOM_STATE,
            report_to="none",
            load_best_model_at_end=False,
            ddp_find_unused_parameters=False,
            remove_unused_columns=True,
            dataset_text_field="text",
            max_length=MAX_SEQ_LENGTH,
            packing=USE_PACKING,
            dataset_num_proc=1,
        )

        console.print("[dim]Initializing trainer...[/dim]")
        trainer = SFTTrainer(
            model=model,
            args=training_args,
            train_dataset=train_dataset,
            eval_dataset=val_dataset,
            processing_class=tokenizer,
        )

        console.print("\n[bold green]Starting QLoRA SFT training with Gemma 2...[/bold green]")
        console.print(f"  Model           : {MODEL_NAME}")
        console.print(f"  max_seq_length  : {MAX_SEQ_LENGTH}")
        console.print(
            f"  batch_size      : {BATCH_SIZE}  "
            f"(grad_accum={GRAD_ACCUM_STEPS} -> effective={BATCH_SIZE * GRAD_ACCUM_STEPS})"
        )
        console.print(f"  max_steps       : {MAX_STEPS}")
        console.print(f"  precision       : {'bf16' if use_bf16 else 'fp16'}")
        console.print(f"  lora_r          : {LORA_R}")
        console.print(f"  max_grad_norm   : {MAX_GRAD_NORM}\n")

        if torch.cuda.is_available():
            console.print("[dim]Initial GPU memory:[/dim]")
            console.print(f"  Allocated: {torch.cuda.memory_allocated() / 1024**3:.2f} GB")
            console.print(f"  Reserved:  {torch.cuda.memory_reserved() / 1024**3:.2f} GB\n")

        trainer_stats = trainer.train()

        lora_out = ROOT / "models" / version / "lora"
        lora_out.mkdir(parents=True, exist_ok=True)

        model.save_pretrained(str(lora_out))
        tokenizer.save_pretrained(str(lora_out))

        config_out = ROOT / "models" / version / "training_config.yaml"
        training_config = {
            "model_name": MODEL_NAME,
            "max_seq_length": MAX_SEQ_LENGTH,
            "batch_size": BATCH_SIZE,
            "grad_accum_steps": GRAD_ACCUM_STEPS,
            "max_steps": MAX_STEPS,
            "learning_rate": LEARNING_RATE,
            "lora_r": LORA_R,
            "lora_alpha": LORA_ALPHA,
            "lora_dropout": LORA_DROPOUT,
            "optimizer": OPTIMIZER,
            "scheduler": SCHEDULER_TYPE,
            "max_grad_norm": MAX_GRAD_NORM,
            "version": version,
            "backend": "transformers+peft",
        }
        with open(config_out, "w") as f:
            yaml.dump(training_config, f)

        runtime_mins = trainer_stats.metrics.get("train_runtime", 0) / 60
        final_loss = trainer_stats.metrics.get("train_loss", 0)

        console.print(
            f"\n[bold green][OK] Training complete![/bold green]\n"
            f"  Steps      : {MAX_STEPS}\n"
            f"  Duration   : {runtime_mins:.1f} minutes\n"
            f"  Final loss : {final_loss:.4f}\n"
            f"  Adapters   : [dim]{lora_out}[/dim]\n"
            f"  Config     : [dim]{config_out}[/dim]\n"
        )

        del model
        del trainer
        torch.cuda.empty_cache()
        gc.collect()

    except ImportError as e:
        console.print(f"[red]Import error: {e}[/red]")
        console.print(
            "[yellow]Required packages: torch, transformers, peft, trl, bitsandbytes, datasets[/yellow]"
        )
        console.print(
            "[yellow]If you see torchao/triton errors, run: pip uninstall -y torchao[/yellow]"
        )
        raise

    except RuntimeError as e:
        if "out of memory" in str(e).lower():
            console.print("\n[red]OUT OF MEMORY ERROR[/red]")
            console.print("[yellow]Try these fixes:[/yellow]")
            console.print("  1. Reduce MAX_SEQ_LENGTH to 256")
            console.print("  2. Reduce LORA_R to 4")
            console.print("  3. Close all other GPU applications")
        else:
            console.print(f"[red]Runtime error: {e}[/red]")
        raise


if __name__ == "__main__":
    main()
