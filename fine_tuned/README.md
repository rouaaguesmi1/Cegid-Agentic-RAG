# Cegid Retail Fine-Tuning Pipeline

This folder contains the fine-tuning pipeline and exported model package used by the RAG Intelligence System's optional `cegid` mode. It is separate from the live backend ingestion flow: the backend indexes uploaded PDFs for retrieval, while this folder builds a domain-adapted Cegid Retail language model from a larger documentation corpus.

The current checked-in model generation is version `1.0.0`, based on `unsloth/gemma-2-2b-it-bnb-4bit` with LoRA adapters trained through the HuggingFace, PEFT, TRL, and bitsandbytes stack.

## What This Folder Does

- Extracts Cegid Retail PDFs into Markdown, tables, image assets, and metadata.
- Cleans and deduplicates extracted Markdown.
- Builds schema-shaped semantic chunks with embedded table/image metadata.
- Generates synthetic instruction/answer records from chunks.
- Filters, validates, deduplicates, and splits the dataset.
- Audits token lengths and writes dataset lineage reports.
- Fine-tunes a 4-bit Gemma 2 model with QLoRA.
- Evaluates the LoRA adapter against test documents that were not used for training.
- Exports LoRA, merged-model, and RAG-ready wrapper artifacts.
- Provides a backend-facing `FineTunedCegidAssistant` class.

## Current Status

> **Keep `cegid` mode disabled until the model is retrained.** Version `1.0.0` is not good enough to answer users:
>
> - It was trained for 200 steps of 8 examples, about 1,600 of 27,413 training records (6%).
> - It scored 0.42 on 50 test records, and 0 of 7 on edge cases.
> - The test was also flawed. Every evaluated answer still contained the question, records from one document could be in both the training and test splits, and "correct" only means ROUGE-L above 0.3. Rescoring the 50 saved answers without the question gives roughly 0.48, which is still weak.
>
> The scripts are fixed, but `1.0.0` has not been retrained or re-evaluated. To get a usable result, run phases 6 to 9 again under a new version with many more training steps, and compare it with the normal RAG answers.

Model `1.0.0` was built from this dataset. The split files themselves are not in the current checkout (`dataset/1.0.0/train`, `validation` and `test` are empty), so phases 5 and 6 have to run again before any training or evaluation:

| Artifact | Current value |
| --- | --- |
| Dataset version | `1.0.0` |
| Source PDFs processed | `263` |
| Cleaned files saved | `255` |
| Duplicates removed | `8` |
| Clean records after QC | `32,254` |
| Train split | `27,413` records |
| Validation split | `3,220` records |
| Test split | `1,621` records |
| Fine-tuned base | `unsloth/gemma-2-2b-it-bnb-4bit` |
| Training backend | `transformers+peft` |
| Training limit | `200` steps |
| Evaluation sample | `50` test records |
| Average ROUGE-L | `0.2849` |
| Average BERTScore F1 | `0.8725` |
| Heuristic accuracy | `0.42` (see the warning above) |

These metrics come from:

- `dataset/1.0.0/dataset_metadata.json`
- `models/1.0.0/training_config.yaml`
- `evaluation/1.0.0/reports/metrics_summary.json`
- `evaluation/1.0.0/reports/token_audit.json`

## Important Model Note

There are two model references in this folder:

| Location | Meaning |
| --- | --- |
| `configs/pipeline_config.yaml` and `configs/training_config.yaml` | Planned/general pipeline configuration. These still mention Qwen/Unsloth defaults in places. |
| `scripts/08_fine_tune.py`, `models/1.0.0/training_config.yaml`, and `models/1.0.0/rag_model/` | The actual current `1.0.0` model path, trained/exported around Gemma 2. |

For the current app integration, treat `models/1.0.0/*` as the source of truth.

## Folder Structure

| Path | Purpose |
| --- | --- |
| `assistant.py` | Backend-facing HuggingFace/PyTorch assistant used by `backend/core/generate/cegid_service.py`. |
| `configs/` | YAML configuration for extraction, pipeline orchestration, training, and evaluation. |
| `data/` | Raw source PDF corpus. |
| `extracted/` | Markdown, cleaned Markdown, metadata, tables, and image assets generated from source PDFs. |
| `dataset/raw/` | Per-document raw chunk JSONL files. |
| `dataset/1.0.0/` | Versioned chunks, synthetic dataset, clean dataset, splits, and lineage metadata. |
| `evaluation/` | Dataset reports, token audit, evaluation outputs, charts, and error analysis. |
| `models/1.0.0/lora/` | Fine-tuned LoRA adapter. |
| `models/1.0.0/rag_model/adapter/` | RAG-ready adapter package. |
| `models/1.0.0/rag_model/merged/` | Merged HuggingFace model package. |
| `models/1.0.0/rag_model/*.py` | Local inference wrappers and interactive test scripts. |
| `notebooks/` | Exploratory data analysis helper. |
| `prompt_engine/` | Prompt-template classes used by dataset generation and local model wrappers. |
| `schemas/` | JSON schemas for chunks, QA pairs, and dataset metadata. |
| `scripts/` | Numbered pipeline scripts and utilities. |
| `requirements_finetune.txt` | Python dependencies for extraction, dataset creation, training, and evaluation. |

Generated folders such as `venv/`, `__pycache__/`, `unsloth_compiled_cache/`, model weights, extracted images, and dataset outputs can be large. Treat them as local artifacts unless you intentionally version them.

## Pipeline Overview

```mermaid
flowchart TD
    PDF["data/ PDFs"] --> P1["01_extract_pdfs.py"]
    P1 --> MD["extracted/markdown, tables, images, metadata"]
    MD --> P2["02_clean_and_deduplicate.py"]
    P2 --> CLEAN["extracted/cleaned_markdown"]
    CLEAN --> P3["03_semantic_chunking.py"]
    P3 --> RAW["dataset/raw/*_chunks.jsonl"]
    RAW --> P4["04_metadata_engineering.py"]
    P4 --> CHUNKS["dataset/{version}/raw_chunks.jsonl"]
    CHUNKS --> P5["05_generate_dataset.py"]
    P5 --> SYN["raw_synthetic_dataset.jsonl"]
    SYN --> P6["06_quality_control.py"]
    P6 --> SPLITS["train, validation, test"]
    SPLITS --> P7["07_dataset_stats.py"]
    P7 --> META["dataset_metadata.json and reports"]
    SPLITS --> P8["08_fine_tune.py"]
    P8 --> LORA["models/{version}/lora"]
    LORA --> P9["09_evaluate.py"]
    LORA --> P10["10_export_gguf.py"]
    LORA --> PKG["models/{version}/rag_model"]
```

## Setup

Create and activate a dedicated Python environment from `fine_tuned/`:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements_finetune.txt
```

For OpenAI-based dataset generation, the script loads `../backend/.env`, so make sure the backend `.env` contains:

```env
OPENAI_API_KEY=your_key_here
OPENAI_CHAT_MODEL=gpt-4o-mini
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=llama3
```

For Ollama-based generation, set `llm.preferred_backend: ollama` in `configs/pipeline_config.yaml` and make sure the local Ollama model is available.

For fine-tuning, a CUDA GPU is expected. `scripts/08_fine_tune.py` aborts on CPU because training is not practical there.

## Running the Pipeline

Run all phases declared by the orchestrator:

```powershell
cd fine_tuned
python scripts/run_pipeline.py --version 1.0.0
```

Run selected phases:

```powershell
python scripts/run_pipeline.py --version 1.0.0 --phases 1 2 3
python scripts/run_pipeline.py --version 1.0.0 --phases 4 5 6 7
python scripts/run_pipeline.py --version 1.0.0 --phases 8 9 10
```

You can also run scripts directly:

```powershell
python scripts/01_extract_pdfs.py
python scripts/05_generate_dataset.py --limit 100 --workers 4
python scripts/token_audit.py
```

## Phase Reference

| Phase | Script | Reads | Writes |
| --- | --- | --- | --- |
| 1 | `scripts/01_extract_pdfs.py` | `data/` PDFs | `extracted/markdown`, `extracted/tables`, `extracted/images`, `extracted/metadata` |
| 2 | `scripts/02_clean_and_deduplicate.py` | `extracted/markdown` | `extracted/cleaned_markdown`, cleaning summary |
| 3 | `scripts/03_semantic_chunking.py` | cleaned Markdown plus metadata/images/tables | `dataset/raw/*_chunks.jsonl`, chunking stats |
| 4 | `scripts/04_metadata_engineering.py` | `dataset/raw` | `dataset/{version}/raw_chunks.jsonl` |
| 5 | `scripts/05_generate_dataset.py` | `raw_chunks.jsonl` | `raw_synthetic_dataset.jsonl`, `chunk_dedup_store.jsonl` |
| 6 | `scripts/06_quality_control.py` | `raw_synthetic_dataset.jsonl` | `clean_dataset.jsonl`, train/validation/test splits by source document |
| 7 | `scripts/07_dataset_stats.py` | versioned splits | `dataset_metadata.json`, HTML dataset report |
| 8 | `scripts/08_fine_tune.py` | train/validation splits | `models/{version}/checkpoints`, `models/{version}/lora`, training config |
| 9 | `scripts/09_evaluate.py` | test split and LoRA adapter | taxonomy result folders and `metrics_summary.json` |
| 10 | `scripts/10_export_gguf.py` | LoRA adapter | merged folder, mock GGUF files, Ollama `Modelfile` |

There is also `scripts/10_rag_integration.py`, which packages a LoRA adapter and merged model into `models/{version}/rag_model`. That script expects a `fine_tuned/templates/` folder, but the repository currently already contains the produced package under `models/1.0.0/rag_model/`.

## Data Contracts

The pipeline is schema-first:

| Schema | Use |
| --- | --- |
| `schemas/chunk_schema.json` | Validates semantic chunks with source, product, module, section, text, tables, embedded images, language, token count, and extraction metadata. |
| `schemas/qa_schema.json` | Validates synthetic instruction/response records, task type, difficulty, source chunk id, confidence, prompt version, messages, metadata, and quality flags. |
| `schemas/dataset_metadata.json` | Defines dataset lineage, source hash, statistics, cleaning metrics, quality metrics, and parent-version metadata. |

Phase 4 validates chunks. Phase 6 validates QA pairs, normalizes known aliases such as `direct_qa -> qa` and `singlepass_v1 -> 1.1.0`, filters noisy records, removes duplicates, and writes splits.

## Prompt Engine

`prompt_engine/` provides reusable prompt classes:

- `DirectQAPrompt`
- `TroubleshootingPrompt`
- `ProceduralPrompt`
- `ComparisonPrompt`
- `ScenarioPrompt`
- `MultiHopPrompt`
- `SummarizationPrompt`
- `ExpertExplanationPrompt`

`get_prompt_engine(prompt_type)` maps aliases such as `direct_qa`, `procedural`, and `scenario_based` to canonical prompt classes.

The current `scripts/05_generate_dataset.py` uses a newer single-pass prompt directly for speed. The prompt engine is still used by local inference wrappers such as `models/1.0.0/rag_model/fast_rag_model.py`.

## Synthetic Dataset Generation

Phase 5 is designed to avoid long-running chunk failures:

- One LLM call per chunk.
- Hard chunk cap of `3,000` characters.
- Per-call timeout of `45` seconds.
- Thread pool processing with default `10` workers.
- Persistent `chunk_dedup_store.jsonl` so reruns skip already-processed chunks.
- Output is appended to `raw_synthetic_dataset.jsonl`.

Records are written in chat/SFT format with `system`, `user`, and `assistant` messages.

## Training

`scripts/08_fine_tune.py` trains Gemma 2 with LoRA:

| Setting | Value |
| --- | --- |
| Base model | `unsloth/gemma-2-2b-it-bnb-4bit` |
| Sequence length | `512` |
| Batch size | `1` |
| Gradient accumulation | `8` |
| Max steps | `200` |
| Learning rate | `2e-4` |
| LoRA rank | `8` |
| LoRA alpha | `16` |
| LoRA dropout | `0.1` |
| Optimizer | `adamw_8bit` |
| Scheduler | `linear` |
| Training target | low-VRAM Windows/CUDA setup |

The output adapter is saved to:

```text
models/1.0.0/lora
```

## Evaluation

`scripts/09_evaluate.py` loads the base Gemma 2 model and the LoRA adapter, then evaluates test examples with:

- ROUGE-L.
- Optional BERTScore.
- A simple correctness heuristic (ROUGE-L above 0.3), with a 95% confidence interval. It measures wording, not factual correctness.
- Taxonomy buckets:
  - `factual_accuracy`
  - `workflow_understanding`
  - `edge_cases`
  - `multilingual`

It evaluates a random sample of 300 records by default (`--samples 0` for the whole test split) and reports the number of records in every bucket.

Summary of `1.0.0`, produced by the old script:

```text
total_evaluated: 50
avg_rougeL: 0.2849
avg_bertscore_f1: 0.8725
overall_accuracy: 0.42
```

Detailed results are in:

```text
evaluation/1.0.0/reports/metrics_summary.json
```

## Token Audit

`scripts/token_audit.py` checks exact tokenizer lengths against the fast `len(text) // 4` approximation.

Current train-split audit:

| Metric | Value |
| --- | --- |
| Records | `27,413` |
| Average exact tokens | `38.69` |
| Median exact tokens | `37` |
| P95 exact tokens | `57` |
| P99 exact tokens | `77` |
| Max exact tokens | `524` |
| Approximation error | `28.03%` |

Reports are written to:

```text
evaluation/1.0.0/reports/token_audit.json
evaluation/1.0.0/reports/token_audit_report.txt
```

## Backend Integration

The backend uses this path:

```text
backend/core/generate/cegid_service.py
```

That service imports:

```python
from assistant import FineTunedCegidAssistant
```

After retraining, enable the mode in `backend/.env`:

```env
FINE_TUNED_CEGID_ENABLED=true
FINE_TUNED_CEGID_MODEL_PATH=C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model\merged
```

Then start the backend and query with:

```json
{
  "query": "How do I configure Cegid Retail Y2?",
  "mode": "cegid",
  "session_id": "test-session"
}
```

When `FINE_TUNED_CEGID_ENABLED=false`, the backend falls back from `cegid` mode to classic RAG.

## Local Model Package

The RAG-ready package lives at:

```text
models/1.0.0/rag_model
```

Important files:

| File | Purpose |
| --- | --- |
| `cegid_rag_model.py` | General wrapper that loads adapter or merged model and supports context injection. |
| `fast_rag_model.py` | Faster local wrapper with prompt-engine integration. |
| `cegid_chat.py` | Interactive CLI chat loop. |
| `test.py` | Interactive local test script. |
| `rag_integration_example.py` | Minimal example of replacing LLM generation in a RAG flow. |
| `prompt_adapter.py` | Fallback prompt adapter for the local model package. |
| `adapter/` | LoRA adapter files and tokenizer config. |
| `merged/` | Merged HuggingFace model files and tokenizer config. |

Run a local interactive test from the package folder:

```powershell
cd fine_tuned\models\1.0.0\rag_model
python test.py
```

## Known Caveats

- Several older comments and config files still mention Qwen/Unsloth. The current `1.0.0` implementation trains and evaluates Gemma 2 with `transformers+peft`.
- `assistant.py` defaults to `fine_tuned/models/merged`, but the checked-in merged package is under `fine_tuned/models/1.0.0/rag_model/merged`. Set `FINE_TUNED_CEGID_MODEL_PATH` explicitly for backend use.
- `scripts/10_export_gguf.py` currently writes mock GGUF contents if real Unsloth/llama.cpp export is unavailable. Treat those GGUF files as placeholders unless you run a real quantization flow.
- `scripts/10_rag_integration.py` references `fine_tuned/templates/`, which is not present in this checkout. The produced `rag_model` package is already checked in under `models/1.0.0/rag_model/`.
- Some generated scripts and older docs contain mojibake from previous encoding issues. This README is intentionally rewritten in plain ASCII.
- The current accuracy metric is heuristic and based on a small sample of 50 examples; use it as a development signal, not a production acceptance score.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| No PDFs found | Place source PDFs under `fine_tuned/data/` or update `configs/extraction_config.yaml`. |
| Phase 5 generates nothing | Check `OPENAI_API_KEY`, `llm.preferred_backend`, Ollama availability, and per-call timeouts. |
| Schema validation rejects records | Check `qa_schema.json`, prompt version aliases, and required fields. |
| Training aborts on CPU | Use a CUDA machine; the script intentionally exits on CPU. |
| CUDA out of memory | Reduce `MAX_SEQ_LENGTH`, `LORA_R`, or close other GPU processes. |
| Backend `cegid` mode cannot load model | Set `FINE_TUNED_CEGID_MODEL_PATH` to `fine_tuned\models\1.0.0\rag_model\merged` or another valid HuggingFace model folder. |
| Local model wrapper cannot find files | Run from `fine_tuned\models\1.0.0\rag_model` or pass `model_path` explicitly. |

