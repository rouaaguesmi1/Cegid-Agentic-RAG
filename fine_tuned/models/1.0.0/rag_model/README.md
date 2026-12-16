````markdown
# RAG Model Package (Phase 10 - Production Export)

## Overview

This package contains a production-ready fine-tuned language model integrated for Retrieval-Augmented Generation (RAG) workflows.

It is designed to plug directly into an existing RAG pipeline with minimal integration overhead, replacing standard LLM API calls with a locally hosted, domain-adapted model.

The model is based on a fine-tuned Gemma 2 architecture (LoRA-based adaptation), optimized for lightweight inference and retrieval-conditioned generation.

---

## System Architecture

The exported system is composed of three layers:

### 1. Base Model Layer`unsloth/gemma-2-2b-it-bnb-4bit`
- Foundation model: 
- Responsible for general language generation capabilities
- Loaded only when using LoRA adapter mode

### 2. Adaptation Layer (LoRA)
- Fine-tuned weights stored in `adapter/`
- Injects domain-specific knowledge (retail / Cegid context)
- Lightweight (~16MB)
- Recommended production mode

### 3. RAG Integration Layer
- Wrapper class: `CegidRAGModel`
- Handles:
  - Prompt formatting
  - Context injection
  - Tokenization
  - Generation decoding
- Provides a clean API for external systems

---

## Directory Structure

```text
rag_model/
│
├── adapter/                     # LoRA fine-tuned weights (recommended)
│   ├── adapter_model.bin
│   ├── adapter_config.json
│   ├── tokenizer.json
│   ├── tokenizer_config.json
│   └── special_tokens_map.json
│
├── merged/                      # Fully merged model (optional heavy deployment)
│   ├── config.json
│   ├── model.safetensors / pytorch_model.bin
│   ├── tokenizer.json
│   └── tokenizer_config.json
│
├── cegid_rag_model.py          # Core inference wrapper
├── rag_integration_example.py  # Reference RAG pipeline integration
└── README.md                   # This file
````

---

## Installation Requirements

### Python Dependencies

```bash
pip install torch transformers peft accelerate pyyaml rich
```

### Hardware Requirements

| Mode     | GPU Memory | Notes                      |
| -------- | ---------- | -------------------------- |
| Adapter  | ~3–4 GB    | Recommended (efficient)    |
| Merged   | ~6–8 GB    | Standalone deployment mode |
| CPU mode | Slow       | Not recommended for prod   |

---

## Quick Start

### 1. Load Model

```python
from cegid_rag_model import CegidRAGModel

model = CegidRAGModel()
```

---

### 2. Basic Generation

```python
response = model.generate(
    question="How do I reset my password?"
)

print(response)
```

---

### 3. RAG-Enhanced Generation

```python
context = """
Password resets are performed via Settings > Security.
Passwords expire every 90 days for security reasons.
"""

response = model.generate(
    question="How can I reset my password?",
    context=context
)
```

---

## RAG Pipeline Integration

### Standard Workflow

Your existing RAG pipeline likely follows this structure:

1. Query input
2. Vector database retrieval
3. Context assembly
4. LLM generation

Replace only Step 4.

---

### Before (Generic LLM API)

```python
response = openai.ChatCompletion.create(
    model="gpt-4",
    messages=[...]
)
```

---

### After (Fine-tuned Local Model)

```python
from cegid_rag_model import CegidRAGModel

model = CegidRAGModel()

context = "\n".join(retrieved_documents)

response = model.generate(
    question=user_query,
    context=context
)
```

---

## API Reference

### `CegidRAGModel`

#### Constructor

```python
CegidRAGModel(
    model_path: str = None,
    base_model: str = "unsloth/gemma-2-2b-it-bnb-4bit",
    device: str = "cuda" | "cpu"
)
```

* `model_path`: Path to adapter or merged model
* `base_model`: Base transformer model
* `device`: Execution device

---

#### Methods

### 1. `generate()`

```python
generate(
    question: str,
    context: Optional[str] = None,
    max_new_tokens: int = 256,
    temperature: float = 0.7
) -> str
```

Generates a response conditioned on optional retrieved context.

---

### 2. `rag_pipeline()`

```python
rag_pipeline(
    question: str,
    documents: List[str]
) -> str
```

Full RAG pipeline abstraction:

* Concatenates retrieved documents
* Injects into prompt
* Generates final answer

---

### 3. `batch_generate()`

```python
batch_generate(
    questions: List[str],
    contexts: Optional[List[str]]
) -> List[str]
```

Efficient batch inference for multiple queries.

---

## Prompt Format

The model uses Gemma instruction formatting:

```text
<start_of_turn>user
Context: ...
Question: ...
<end_of_turn>
<start_of_turn>model
```

Without context:

```text
<start_of_turn>user
{question}
<end_of_turn>
<start_of_turn>model
```

---

## Performance Characteristics

### Inference Benchmarks

| Metric     | Value           |
| ---------- | --------------- |
| Latency    | 2–5 seconds     |
| GPU Memory | ~3.5 GB         |
| Model Size | 16 MB (adapter) |
| Throughput | Medium          |

---

### Quality Metrics

| Metric    | Score |
| --------- | ----- |
| ROUGE     | 0.285 |
| BERTScore | 0.873 |

---

## Deployment Modes

### 1. Recommended: Adapter Mode

* Uses LoRA weights
* Fast loading
* Minimal memory usage
* Ideal for RAG systems

---

### 2. Merged Mode

* Fully merged weights
* Self-contained model
* Larger memory footprint
* Useful for standalone deployment

---

## Singleton Pattern (Production Use)

```python
from cegid_rag_model import get_model

model = get_model()
```

Ensures:

* Single GPU load
* Memory efficiency
* Faster initialization

---

## Testing

Run model directly:

```bash
python cegid_rag_model.py
```

Expected output:

* Sample Q&A responses
* Model load confirmation
* GPU memory usage (if applicable)

---

## Integration Notes

### Best Practices

* Load model once at startup
* Reuse singleton instance
* Batch queries when possible
* Always pass retrieved context when available

---

### Common Mistakes

* Reloading model per request (slow)
* Passing unfiltered raw documents
* Using merged model unnecessarily
* Ignoring max token constraints

---

## Upgrade Paths

Future improvements can include:

* vLLM integration for faster inference
* Quantized INT4/INT8 deployment
* Streaming token generation
* Multi-query reranking pipeline
* Hybrid sparse+dense retrieval fusion

---
## Use Model 

# In your RAG system code
import sys
from pathlib import Path

# Add the model path
model_folder = Path(r'C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model')
sys.path.append(str(model_folder))

# Import and use
from cegid_rag_model import CegidRAGModel

# Initialize (use the adapter for faster loading)
model = CegidRAGModel(model_path=str(model_folder / "adapter"))

# Use in your RAG pipeline
answer = model.generate(question, context)
## Summary

This package transforms a fine-tuned transformer into a:

* production-ready inference engine
* RAG-native generation system
* plug-and-play AI backend component

It replaces external LLM dependency with a domain-adapted local intelligence layer optimized for retrieval-conditioned reasoning.
u
```
```


cd C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model
python cegid_rag_model.py
cd C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned && .venv\Scripts\activate && cd models\1.0.0\rag_model && python cegid_rag_model.py