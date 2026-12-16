"""
Token Audit Utility for Cegid Gemma 2 Model
============================================
Compares exact HuggingFace tokenization with fast approximations
and generates metrics for input/output length distribution.
Specifically tuned for Gemma 2 tokenizer with progress tracking.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)


class CegidTokenAuditor:
    """Token auditor specifically for Cegid's fine-tuned Gemma 2 model."""
    
    def __init__(self, model_path: Optional[str] = None):
        """
        Initialize token auditor.
        
        Args:
            model_path: Path to fine-tuned model (uses merged model if available)
        """
        self.tokenizer = None
        self.model_path = model_path or self._find_model_path()
        
        if self.model_path:
            self._load_tokenizer()
    
    def _find_model_path(self) -> Optional[str]:
        """Auto-detect the fine-tuned model path."""
        possible_paths = [
            Path(r"C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model\merged"),
            Path(r"C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model\adapter"),
            Path(r"C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\lora"),
        ]
        
        for path in possible_paths:
            if path.exists():
                log.info(f"Found model at: {path}")
                return str(path)
        
        log.warning("No fine-tuned model found, using base Gemma tokenizer")
        return "google/gemma-2-2b-it"
    
    def _load_tokenizer(self):
        """Load the tokenizer from the fine-tuned model."""
        try:
            from transformers import AutoTokenizer
            
            self.tokenizer = AutoTokenizer.from_pretrained(
                self.model_path,
                trust_remote_code=True
            )
            
            if self.tokenizer.pad_token is None:
                self.tokenizer.pad_token = self.tokenizer.eos_token
            
            log.info(f"Loaded tokenizer from {self.model_path}")
            
        except Exception as e:
            log.warning(f"Could not load tokenizer from {self.model_path}: {e}")
            log.warning("Falling back to base Gemma tokenizer")
            
            try:
                from transformers import AutoTokenizer
                self.tokenizer = AutoTokenizer.from_pretrained(
                    "google/gemma-2-2b-it",
                    trust_remote_code=True
                )
            except Exception as e2:
                log.error(f"Could not load any tokenizer: {e2}")
                self.tokenizer = None
    
    def count_tokens_exact(self, text: str) -> int:
        """Count exact tokens using the tokenizer."""
        if self.tokenizer:
            return len(self.tokenizer.encode(text, add_special_tokens=False))
        else:
            return max(1, len(text) // 4)
    
    def count_tokens_approx(self, text: str) -> int:
        """Fast approximation (4 chars per token for English/French)."""
        return max(1, len(text) // 4)
    
    def audit_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Audit a single record."""
        instruction = record.get("instruction", "")
        response = record.get("response", "")
        combined = f"{instruction} {response}"
        
        exact = self.count_tokens_exact(combined)
        approx = self.count_tokens_approx(combined)
        
        instruction_tokens = self.count_tokens_exact(instruction)
        response_tokens = self.count_tokens_exact(response)
        
        return {
            "type": record.get("type", "qa"),
            "difficulty": record.get("difficulty", "intermediate"),
            "combined_tokens_exact": exact,
            "combined_tokens_approx": approx,
            "instruction_tokens": instruction_tokens,
            "response_tokens": response_tokens,
            "approx_error_pct": round(abs(exact - approx) / exact * 100, 2) if exact > 0 else 0,
        }
    
    def audit_dataset(self, records: List[Dict[str, Any]], show_progress: bool = True) -> Dict[str, Any]:
        """
        Audit entire dataset with progress bar and batch processing.
        
        Args:
            records: List of records to audit
            show_progress: Whether to show progress bar
        
        Returns:
            Dictionary with statistics
        """
        if not records:
            return {"error": "No records to audit"}
        
        total_records = len(records)
        batch_size = 1000
        audited_records = []
        
        print(f"\nAuditing {total_records:,} records...")
        print(f"Batch size: {batch_size:,} records per batch")
        print(f"Total batches: {(total_records + batch_size - 1) // batch_size}\n")
        
        start_time = time.time()
        
        # Process in batches with progress bar
        for batch_start in range(0, total_records, batch_size):
            batch_end = min(batch_start + batch_size, total_records)
            batch = records[batch_start:batch_end]
            
            # Process batch
            batch_results = [self.audit_record(r) for r in batch]
            audited_records.extend(batch_results)
            
            # Show progress
            if show_progress:
                percent = (batch_end / total_records) * 100
                elapsed = time.time() - start_time
                rate = batch_end / elapsed if elapsed > 0 else 0
                eta = (total_records - batch_end) / rate if rate > 0 else 0
                
                # Create progress bar
                bar_length = 40
                filled = int(bar_length * batch_end // total_records)
                bar = "#" * filled + "-" * (bar_length - filled)
                
                print(f"\rProgress: |{bar}| {percent:.1f}% ({batch_end:,}/{total_records:,}) | "
                      f"Speed: {rate:.0f} rec/sec | ETA: {eta:.0f} sec", 
                      end="", flush=True)
        
        elapsed_total = time.time() - start_time
        print(f"\n\nCompleted! Total time: {elapsed_total:.1f} seconds")
        print(f"Average speed: {total_records / elapsed_total:.0f} records/sec\n")
        
        # Calculate statistics
        exact_tokens = [r["combined_tokens_exact"] for r in audited_records]
        approx_tokens = [r["combined_tokens_approx"] for r in audited_records]
        instruction_tokens = [r["instruction_tokens"] for r in audited_records]
        response_tokens = [r["response_tokens"] for r in audited_records]
        
        # Group by type
        by_type = {}
        for record in audited_records:
            qtype = record["type"]
            if qtype not in by_type:
                by_type[qtype] = []
            by_type[qtype].append(record["combined_tokens_exact"])
        
        # Group by difficulty
        by_difficulty = {}
        for record in audited_records:
            difficulty = record["difficulty"]
            if difficulty not in by_difficulty:
                by_difficulty[difficulty] = []
            by_difficulty[difficulty].append(record["combined_tokens_exact"])
        
        # Calculate percentiles
        sorted_tokens = sorted(exact_tokens)
        
        stats = {
            "total_records": len(records),
            "avg_tokens_exact": round(sum(exact_tokens) / len(exact_tokens), 2),
            "avg_tokens_approx": round(sum(approx_tokens) / len(approx_tokens), 2),
            "avg_instruction_tokens": round(sum(instruction_tokens) / len(instruction_tokens), 2),
            "avg_response_tokens": round(sum(response_tokens) / len(response_tokens), 2),
            "median_tokens_exact": sorted_tokens[len(sorted_tokens) // 2],
            "p95_tokens_exact": sorted_tokens[int(len(sorted_tokens) * 0.95)],
            "p99_tokens_exact": sorted_tokens[int(len(sorted_tokens) * 0.99)],
            "max_tokens_exact": max(exact_tokens),
            "min_tokens_exact": min(exact_tokens),
            "std_tokens_exact": round(self._std_dev(exact_tokens), 2),
            "approx_error_avg_pct": round(sum(r["approx_error_pct"] for r in audited_records) / len(audited_records), 2),
            "tokenizer_used": str(self.model_path) if self.tokenizer else "approximation",
            "processing_time_seconds": round(elapsed_total, 2),
            "processing_rate_per_second": round(total_records / elapsed_total, 0),
            "by_type": {
                qtype: {
                    "count": len(tokens),
                    "avg_tokens": round(sum(tokens) / len(tokens), 2),
                    "min_tokens": min(tokens),
                    "max_tokens": max(tokens),
                }
                for qtype, tokens in by_type.items()
            },
            "by_difficulty": {
                diff: {
                    "count": len(tokens),
                    "avg_tokens": round(sum(tokens) / len(tokens), 2),
                }
                for diff, tokens in by_difficulty.items()
            },
            "token_distribution": {
                "0-50": len([t for t in exact_tokens if t <= 50]),
                "51-100": len([t for t in exact_tokens if 51 <= t <= 100]),
                "101-200": len([t for t in exact_tokens if 101 <= t <= 200]),
                "201-400": len([t for t in exact_tokens if 201 <= t <= 400]),
                "401-600": len([t for t in exact_tokens if 401 <= t <= 600]),
                "601-800": len([t for t in exact_tokens if 601 <= t <= 800]),
                "801+": len([t for t in exact_tokens if t > 800]),
            }
        }
        
        # Store for report
        stats['_all_tokens'] = sorted_tokens
        
        return stats
    
    def _std_dev(self, values: List[float]) -> float:
        """Calculate standard deviation."""
        if len(values) < 2:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / (len(values) - 1)
        return variance ** 0.5
    
    def generate_report(self, stats: Dict[str, Any], output_path: Path = None) -> str:
        """Generate a human-readable report."""
        report = []
        report.append("=" * 70)
        report.append("CEGID RAG MODEL - TOKEN AUDIT REPORT")
        report.append("=" * 70)
        report.append(f"\nDataset Statistics:")
        report.append(f"   Total records: {stats['total_records']:,}")
        report.append(f"   Tokenizer: {stats['tokenizer_used']}")
        report.append(f"   Processing time: {stats.get('processing_time_seconds', 0)} seconds")
        report.append(f"   Processing rate: {stats.get('processing_rate_per_second', 0):,.0f} records/sec")
        
        report.append(f"\nToken Counts (Exact):")
        report.append(f"   Average: {stats['avg_tokens_exact']} tokens")
        report.append(f"   Median: {stats['median_tokens_exact']} tokens")
        report.append(f"   P95: {stats['p95_tokens_exact']} tokens")
        report.append(f"   P99: {stats['p99_tokens_exact']} tokens")
        report.append(f"   Range: {stats['min_tokens_exact']} - {stats['max_tokens_exact']} tokens")
        report.append(f"   Std Dev: +-{stats['std_tokens_exact']} tokens")
        
        report.append(f"\nBreakdown:")
        report.append(f"   Instruction avg: {stats['avg_instruction_tokens']} tokens")
        report.append(f"   Response avg: {stats['avg_response_tokens']} tokens")
        report.append(f"   Approximation error: {stats['approx_error_avg_pct']}%")
        
        report.append(f"\nBy Question Type:")
        for qtype, data in stats['by_type'].items():
            report.append(f"   {qtype}: {data['count']:,} items, avg {data['avg_tokens']} tokens (min {data['min_tokens']}-{data['max_tokens']})")
        
        report.append(f"\nBy Difficulty:")
        for diff, data in stats['by_difficulty'].items():
            report.append(f"   {diff}: {data['count']:,} items, avg {data['avg_tokens']} tokens")
        
        report.append(f"\nToken Distribution:")
        total = stats['total_records']
        for range_name, count in stats['token_distribution'].items():
            pct = count / total * 100
            bar_length = 40
            bar_count = int(pct / 2.5)
            bar = "#" * bar_count + "-" * (bar_length - bar_count)
            report.append(f"   {range_name:8}: {count:6,} ({pct:5.1f}%) {bar}")
        
        report.append(f"\nRecommendations:")
        
        max_tokens = stats['max_tokens_exact']
        p99_tokens = stats['p99_tokens_exact']
        
        if max_tokens <= 512:
            report.append(f"   [OK] Current MAX_SEQ_LENGTH=512 is sufficient")
            report.append(f"      (max: {max_tokens}, p99: {p99_tokens})")
        else:
            recommended = min((max_tokens // 128 + 1) * 128, 2048)
            report.append(f"   [WARNING] Consider increasing MAX_SEQ_LENGTH")
            report.append(f"      Current: 512")
            report.append(f"      Recommended: {recommended}")
            report.append(f"      (max token: {max_tokens}, p99: {p99_tokens})")
        
        # Memory estimate
        report.append(f"\nMemory Estimate for Training:")
        report.append(f"   With batch_size=1, max_seq_length={min(512, max_tokens)}")
        approx_memory = 3.5
        report.append(f"   Estimated VRAM: ~{approx_memory} GB")
        
        report.append("\n" + "=" * 70)
        
        report_text = "\n".join(report)
        
        if output_path:
            output_path.write_text(report_text, encoding="utf-8")
            print(f"\nReport saved to: {output_path}")
        
        return report_text


def main():
    """CLI entry point."""
    import sys
    import yaml
    
    # Find project root
    ROOT = Path(__file__).resolve().parents[1]
    
    # Load config
    cfg_path = ROOT / "configs" / "pipeline_config.yaml"
    cfg = {}
    if cfg_path.exists():
        with open(cfg_path) as f:
            cfg = yaml.safe_load(f)
    
    version = cfg.get("pipeline", {}).get("version", "1.0.0")
    
    # Load dataset
    dataset_paths = [
        ROOT / "dataset" / version / "train" / "train.jsonl",
        ROOT / "dataset" / version / "validation" / "validation.jsonl",
        ROOT / "dataset" / version / "test" / "test.jsonl",
        ROOT / "dataset" / version / "clean_dataset.jsonl",
    ]
    
    records = []
    for path in dataset_paths:
        if path.exists():
            print(f"Loading dataset from: {path}")
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try:
                            records.append(json.loads(line))
                        except json.JSONDecodeError:
                            continue
            break
    else:
        print(f"Dataset not found in {ROOT / 'dataset' / version}")
        sys.exit(1)
    
    print(f"Loaded {len(records):,} records\n")
    
    # Run audit
    auditor = CegidTokenAuditor()
    stats = auditor.audit_dataset(records, show_progress=True)
    
    # Generate report
    report_dir = ROOT / "evaluation" / version / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    
    report_path = report_dir / "token_audit_report.txt"
    report = auditor.generate_report(stats, report_path)
    print(report)
    
    # Save JSON version
    json_path = report_dir / "token_audit.json"
    with open(json_path, "w", encoding="utf-8") as f:
        # Remove large data from JSON
        json_stats = {k: v for k, v in stats.items() if not k.startswith('_')}
        json.dump(json_stats, f, indent=2, ensure_ascii=False)
    
    print(f"\nJSON report saved to: {json_path}")
    print(f"\nToken audit complete!")


if __name__ == "__main__":
    main()