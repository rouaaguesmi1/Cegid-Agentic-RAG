"""
Phase 9 — Restructured Evaluation Pipeline
===========================================
Runs evaluation on versioned test sets using the fine-tuned Gemma 2 model,
groups items into taxonomy folders, computes ROUGE/BERTScore/NLI metrics,
and triggers error analysis.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

import torch
import yaml
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

console = Console(legacy_windows=False)
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ── Model Configuration ───────────────────────────────────────────────────────
MODEL_NAME = "unsloth/gemma-2-2b-it-bnb-4bit"
LORA_PATH = ROOT / "models" / "1.0.0" / "lora"  # Your fine-tuned adapter
MAX_NEW_TOKENS = 256
DEFAULT_SAMPLES = 300
CORRECT_ROUGE_L = 0.3  # heuristic: not a judgement of factual correctness

# Cache for model (load once)
_model = None
_tokenizer = None


def load_model():
    """Load the fine-tuned Gemma 2 model with LoRA adapter."""
    global _model, _tokenizer
    
    if _model is None:
        console.print("[dim]Loading fine-tuned model...[/dim]")
        
        # Check if LoRA adapter exists
        if not LORA_PATH.exists():
            console.print(f"[red]LoRA adapter not found at {LORA_PATH}[/red]")
            console.print("[yellow]Using base model without fine-tuning...[/yellow]")
            _model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                torch_dtype=torch.float16,
                device_map="auto",
                trust_remote_code=True
            )
        else:
            # Load base model
            base_model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                torch_dtype=torch.float16,
                device_map="auto",
                trust_remote_code=True
            )
            # Load and merge LoRA adapter
            _model = PeftModel.from_pretrained(base_model, str(LORA_PATH))
            console.print("[green]✓ Fine-tuned LoRA adapter loaded[/green]")
        
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        if _tokenizer.pad_token is None:
            _tokenizer.pad_token = _tokenizer.eos_token
            
        # Print GPU memory usage
        if torch.cuda.is_available():
            allocated = torch.cuda.memory_allocated() / 1024**3
            console.print(f"[dim]GPU memory: {allocated:.2f} GB allocated[/dim]")
    
    return _model, _tokenizer


def get_prediction(question: str) -> str:
    """Greedy answer from the fine-tuned model, so that runs are reproducible."""
    model, tokenizer = load_model()
    prompt = f"<start_of_turn>user\n{question}<end_of_turn>\n<start_of_turn>model\n"
    inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=512)
    inputs = {k: v.to(next(model.parameters()).device) for k, v in inputs.items()}
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=MAX_NEW_TOKENS,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )
    # Decode only the new tokens. Splitting the decoded text on the turn marker
    # does not work, because skip_special_tokens removes the marker, and the
    # question then counts as part of the answer.
    answer = outputs[0][inputs["input_ids"].shape[1]:]
    return tokenizer.decode(answer, skip_special_tokens=True).strip()


def accuracy_summary(items: list[dict]) -> dict:
    """Metrics with the sample size and a 95% Wilson interval for the accuracy."""
    n = len(items)
    p = sum(i["is_correct"] for i in items) / n
    z = 1.96
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {
        "count": n,
        "avg_rougeL": round(sum(i["rougeL"] for i in items) / n, 4),
        "accuracy": round(p, 4),
        "accuracy_ci95": [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)],
    }


# ── Config Loader ────────────────────────────────────────────────────────────

def load_config() -> dict:
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    if cfg_path.exists():
        with open(cfg_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    return {}


# ── Metrics Calculators ───────────────────────────────────────────────────────

def compute_rouge_score(pred: str, ref: str) -> float:
    """Compute ROUGE-L F1 score."""
    try:
        from rouge_score import rouge_scorer
        scorer = rouge_scorer.RougeScorer(['rougeL'], use_stemmer=True)
        scores = scorer.score(ref, pred)
        return float(scores['rougeL'].fmeasure)
    except ImportError:
        # Fallback: simple token overlap
        pred_words = set(pred.lower().split())
        ref_words = set(ref.lower().split())
        if not ref_words:
            return 0.0
        return len(pred_words.intersection(ref_words)) / len(ref_words)


def compute_bertscore(pred: str, ref: str, lang: str) -> dict:
    """Compute BERTScore (optional - requires bert-score package)."""
    try:
        from bert_score import score
        P, R, F1 = score([pred], [ref], lang=lang, verbose=False)
        return {"precision": float(P[0]), "recall": float(R[0]), "f1": float(F1[0])}
    except ImportError:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}


# ── Taxonomy Mapping ──────────────────────────────────────────────────────────

TAXONOMY_MAP = {
    "qa": "factual_accuracy",
    "expert_explanation": "factual_accuracy",
    "procedure": "workflow_understanding",
    "troubleshooting": "workflow_understanding",
    "scenario": "edge_cases",
    "comparison": "edge_cases",
    "multi_hop": "edge_cases",
    "summarization": "factual_accuracy"
}


# ── Main Entry ────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the fine-tuned model on the test split.")
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLES, help="0 = whole test split")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    cfg = load_config()
    version = cfg.get("pipeline", {}).get("version", "v1")
    
    v_dataset_dir = ROOT / "dataset" / version
    test_path = v_dataset_dir / "test" / "test.jsonl"
    
    if not test_path.exists():
        console.print(f"[yellow]Test dataset not found at {test_path}. Run Phase 6 first.[/yellow]")
        return
        
    console.print(f"\n[bold cyan]Phase 9 — Taxonomy-Structured Evaluation[/bold cyan]")
    console.print(f"Evaluating fine-tuned Gemma 2 model on dataset version [bold]{version}[/bold]\n")
    
    # Check CUDA
    if torch.cuda.is_available():
        console.print(f"[green]GPU: {torch.cuda.get_device_name(0)}[/green]")
        console.print(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB\n")
    else:
        console.print("[yellow]Warning: Running on CPU (will be very slow)[/yellow]\n")
    
    # Load test pairs
    test_pairs = []
    with open(test_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                test_pairs.append(json.loads(line))
                
    console.print(f"Loaded [bold]{len(test_pairs)}[/bold] evaluation items.\n")
    
    if args.samples and len(test_pairs) > args.samples:
        # Random rather than the first rows, so every task type can be represented.
        test_pairs = random.Random(args.seed).sample(test_pairs, args.samples)
        console.print(f"[yellow]Evaluating a random sample of {args.samples}[/yellow]")

    # Run evaluation
    results = []
    n_errors = 0
    taxonomy_buckets: dict[str, list[dict]] = {
        "factual_accuracy": [],
        "workflow_understanding": [],
        "edge_cases": [],
        "multilingual": []
    }
    
    # Pre-load model
    load_model()
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Evaluating test cases...", total=len(test_pairs))
        
        for idx, item in enumerate(test_pairs):
            q = item.get("instruction", "")
            ref = item.get("response", "")
            qtype = item.get("type", "qa")
            lang = item.get("metadata", {}).get("language", "fr")
            difficulty = item.get("difficulty", "intermediate")
            
            # Get prediction from fine-tuned model
            try:
                pred = get_prediction(q)
            except Exception as e:
                # A failed generation is not a wrong answer: count it separately.
                log.error("Prediction failed for item %d: %s", idx, e)
                n_errors += 1
                progress.advance(task)
                continue
            
            # Compute metrics
            rouge_val = compute_rouge_score(pred, ref)
            bertscore = compute_bertscore(pred, ref, lang)
            
            # Determine if answer is correct (simple heuristic)
            is_correct = rouge_val > CORRECT_ROUGE_L
            
            res_item = {
                "id": idx,
                "question": q,
                "reference": ref,
                "prediction": pred,
                "type": qtype,
                "difficulty": difficulty,
                "language": lang,
                "rougeL": rouge_val,
                "bertscore_f1": bertscore["f1"],
                "is_correct": is_correct,
                "timestamp": time.time()
            }
            results.append(res_item)
            
            # Map to structured folder
            bucket = TAXONOMY_MAP.get(qtype, "factual_accuracy")
            if lang not in ["fr", "en"]:
                bucket = "multilingual"
                
            taxonomy_buckets[bucket].append(res_item)
            progress.advance(task)
            
            # Print progress every 10 items
            if (idx + 1) % 10 == 0:
                console.print(f"[dim]  Processed {idx + 1}/{len(test_pairs)}[/dim]")
    
    if not results:
        console.print(f"[red]All {n_errors} predictions failed; no report written.[/red]")
        sys.exit(1)

    # Save category-specific results to structured subfolders
    by_bucket: dict[str, dict] = {}
    for bucket, items in taxonomy_buckets.items():
        if items:  # Only create if not empty
            out_dir = ROOT / "evaluation" / version / bucket
            out_dir.mkdir(parents=True, exist_ok=True)
            
            # Save detailed results
            with open(out_dir / "results.json", "w", encoding="utf-8") as f:
                json.dump({
                    "bucket": bucket,
                    "count": len(items),
                    "results": items
                }, f, indent=2, ensure_ascii=False)
            
            # Calculate bucket-specific metrics
            stats = accuracy_summary(items)
            by_bucket[bucket] = stats

            # Save summary
            with open(out_dir / "summary.json", "w", encoding="utf-8") as f:
                json.dump({
                    "bucket": bucket,
                    **stats,
                }, f, indent=2)
            
            console.print(f"  {bucket}: n={stats['count']}, "
                          f"ROUGE-L {stats['avg_rougeL']:.3f}, accuracy {stats['accuracy']:.0%} "
                          f"(95% CI {stats['accuracy_ci95'][0]:.0%}-{stats['accuracy_ci95'][1]:.0%})")
    
    # Write unified metrics summary file
    summary_path = ROOT / "evaluation" / version / "reports" / "metrics_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    
    avg_rouge = sum(r["rougeL"] for r in results) / max(len(results), 1)
    avg_bertscore = sum(r["bertscore_f1"] for r in results) / max(len(results), 1)
    overall_accuracy = sum(1 for r in results if r["is_correct"]) / max(len(results), 1)
    
    # Breakdown by difficulty
    by_difficulty = {}
    for diff in ["basic", "intermediate", "advanced"]:
        diff_items = [r for r in results if r["difficulty"] == diff]
        if diff_items:
            by_difficulty[diff] = accuracy_summary(diff_items)
    
    # Breakdown by type
    by_type = {}
    for qtype in set(r["type"] for r in results):
        type_items = [r for r in results if r["type"] == qtype]
        by_type[qtype] = accuracy_summary(type_items)
    
    summary = {
        "dataset_version": version,
        "model": str(LORA_PATH),
        "total_evaluated": len(results),
        "prediction_errors": n_errors,
        "correct_threshold_rougeL": CORRECT_ROUGE_L,
        "avg_rougeL": round(avg_rouge, 4),
        "avg_bertscore_f1": round(avg_bertscore, 4),
        "overall_accuracy": round(overall_accuracy, 4),
        "accuracy_ci95": accuracy_summary(results)["accuracy_ci95"],
        "by_bucket": by_bucket,
        "by_difficulty": by_difficulty,
        "by_type": by_type,
        "timestamp": time.time(),
        "results": results  # Include all results for detailed analysis
    }
    
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    
    # Print final summary
    console.print(f"\n[bold green][OK] Phase 9 Evaluation complete![/bold green]")
    console.print(f"\n[bold]📊 Summary Metrics:[/bold]")
    console.print(f"  Total samples: {len(results)}")
    console.print(f"  Average ROUGE-L: {avg_rouge:.4f}")
    console.print(f"  Average BERTScore F1: {avg_bertscore:.4f}")
    console.print(f"  Overall accuracy: {overall_accuracy:.2%}")
    console.print(f"\n[dim]Reports saved to:[/dim]")
    console.print(f"  Main summary: {summary_path}")
    console.print(f"  Taxonomy breakdown: evaluation/{version}/[bucket]/")
    
    # Optional: Generate HTML report
    try:
        from scripts.generate_report import create_evaluation_report
        report_path = ROOT / "evaluation" / version / "reports" / "evaluation_report.html"
        create_evaluation_report(summary, str(report_path))
        console.print(f"  HTML report: {report_path}")
    except ImportError:
        pass
    
    console.print("\n")


if __name__ == "__main__":
    main()