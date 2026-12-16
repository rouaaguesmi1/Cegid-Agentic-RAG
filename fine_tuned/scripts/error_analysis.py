"""
Error Analysis & Diagnostic Loop
================================
Compares model generation outputs against reference ground-truths,
classifies errors, and outputs a diagnostic structured JSON report.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

# ── Resolve project root ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]

log = logging.getLogger(__name__)


def classify_error(prediction: str, reference: str) -> str:
    """Classifies the discrepancy between model prediction and ground truth reference."""
    pred_clean = prediction.strip().lower()
    ref_clean = reference.strip().lower()

    if not pred_clean:
        return "empty_prediction"

    # Check for negative response phrases (hallucination indicator/refusal)
    refusals = ["cannot answer", "not mentioned", "je ne peux pas", "non mentionné", "je ne sais pas"]
    if any(r in pred_clean for r in refusals) and not any(r in ref_clean for r in refusals):
        return "false_refusal"

    # Extract digits to check numerical mismatch (e.g. wrong ports, error codes)
    pred_nums = set(re.findall(r'\b\d+\b', pred_clean))
    ref_nums = set(re.findall(r'\b\d+\b', ref_clean))
    if pred_nums != ref_nums:
        return "numerical_fact_mismatch"

    # Compare Jaccard similarity of words
    pred_words = set(pred_clean.split())
    ref_words = set(ref_clean.split())
    
    if not ref_words:
        return "empty_reference"
        
    overlap = len(pred_words.intersection(ref_words)) / len(ref_words)
    
    if overlap < 0.3:
        return "semantic_drift_high"
    elif overlap < 0.6:
        return "semantic_drift_moderate"
    else:
        return "minor_formatting_difference"


def run_error_analysis(eval_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Runs error analysis classification loop over list of evaluation items."""
    category_counts = {}
    items_analyzed = 0
    errors_detected = 0

    analysis_details = []

    for item in eval_results:
        question = item.get("question", "")
        reference = item.get("reference", "")
        prediction = item.get("prediction", "")
        level = item.get("level", "intermediate")

        err_type = classify_error(prediction, reference)
        items_analyzed += 1

        if err_type != "minor_formatting_difference":
            errors_detected += 1
            category_counts[err_type] = category_counts.get(err_type, 0) + 1

        analysis_details.append({
            "question": question,
            "reference": reference,
            "prediction": prediction,
            "level": level,
            "error_classification": err_type
        })

    error_rate = errors_detected / max(items_analyzed, 1)

    return {
        "summary": {
            "total_items_analyzed": items_analyzed,
            "errors_detected": errors_detected,
            "error_rate": round(error_rate, 4),
            "category_distribution": category_counts
        },
        "details": analysis_details
    }


def main() -> None:
    # Diagnostic command-line runner
    import sys
    
    eval_summary_path = ROOT / "evaluation" /"1.0.0"/ "reports" / "metrics_summary.json"
    if not eval_summary_path.exists():
        print(f"Evaluation results not found at {eval_summary_path}. Run Phase 10 (Evaluation) first.")
        sys.exit(1)
        
    with open(eval_summary_path, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    # extract details list
    results_list = data.get("results", [])
    report = run_error_analysis(results_list)
    
    out_path = ROOT / "evaluation" / "reports" / "error_analysis.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        
    print("Error Analysis Complete:")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
