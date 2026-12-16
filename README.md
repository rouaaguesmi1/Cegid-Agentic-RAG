# RAG Intelligence System

A full-stack retrieval-augmented generation application for asking questions over uploaded PDF documents. The system combines a FastAPI backend, a Next.js frontend, ChromaDB vector storage, BM25 sparse retrieval, optional Redis caching, Prometheus/Grafana monitoring, and optional fine-tuned Cegid model routing.

The application is designed as a document assistant: users sign in, upload PDFs, ask questions, inspect source chunks, generate summaries or reports, manage notes, view documents, and monitor retrieval/generation quality.

## Repository Layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI service, RAG engine, ingestion pipeline, auth, persistence, metrics, PDF/report tools. |
| `frontend/` | Next.js 14 chat workspace with document upload, source inspection, reports, notes, profile, and metrics views. |
| `fine_tuned/` | Cegid Retail fine-tuning pipeline, versioned dataset, evaluation reports, and optional local Cegid model package. |
| `grafana/` | Prometheus scrape config and Grafana provisioning/dashboard files (local + Docker variants). |
| `scripts/` | Helper scripts such as local monitoring startup. |
| `Rapport/` | LaTeX report/thesis material for project documentation. |
| `docker-compose.yml` | Optional Docker infrastructure for Redis, Prometheus, and Grafana. |
| `logs/` | Local service logs created at runtime. |

Generated dependency/runtime folders such as `frontend/node_modules`, `frontend/.next`, `backend/venv`, `backend/__pycache__`, and local data under `backend/data` are not part of the source architecture.

## High-Level Architecture

```mermaid
flowchart LR
    U["User"] --> FE["Next.js frontend"]
    FE -->|/api/backend proxy or NEXT_PUBLIC_API_URL| API["FastAPI backend"]
    API --> AUTH["SQLite auth and user workspace"]
    API --> ING["PDF ingestion"]
    ING --> OCR["Text, tables, OCR, images"]
    ING --> EMB["Embeddings"]
    EMB --> CHROMA["ChromaDB persistent vector store"]
    API --> EX["engine/executor.py\n(mode selection + routing)"]
    EX --> RET["Hybrid retrieval: dense + BM25 + rerank"]
    RET --> GEN["LLM generation: OpenAI or Ollama"]
    RET --> CEGID["Fine-Tuned Cegid Model\n(RAG-grounded)"]
    GEN --> API
    CEGID --> API
    API --> MET["Metrics, logs, feedback"]
    MET --> PROM["Prometheus and Grafana"]
```

## Main Features

- Authenticated user workspace with profile preferences.
- PDF upload, ingestion, chunking, table extraction, OCR, and embedded image extraction.
- Hybrid retrieval using dense ChromaDB search plus BM25 sparse search, fused with Reciprocal Rank Fusion and reranked.
- Multiple answer modes: `fast`, `classic`, `agentic`, `research`, `analysis`, `auto`, and optional `cegid`.
  - The `cegid` mode runs the **full RAG pipeline first** (hybrid retrieval → rerank → context window), then passes the retrieved context to the fine-tuned HuggingFace model. The model answers from the uploaded documentation, not purely from its training weights.
- OpenAI primary provider with optional Ollama local provider/fallback.
- Chat history, source citations, confidence-style metadata, feedback, notes, summaries, and full reports.
- PDF document manager with authenticated view/download/delete.
- Live metrics, offline retrieval evaluation, LIME reranker explanations, Prometheus scraping, and Grafana dashboards.
- English/French UI labels and language-aware backend answer flow.

## Requirements

- Python 3.12 recommended.
- Node.js 18+ or 20+.
- Optional monitoring stack: Redis, Prometheus, Grafana, and MLflow (run locally or via Docker).
- Docker Desktop only if you prefer containerized Redis/Prometheus/Grafana.
- An LLM provider:
  - OpenAI API key for OpenAI mode.
  - Or a running Ollama server with chat and embedding models pulled.
- Tesseract 5 with English and French, to read scanned pages (see [backend/README.md](backend/README.md#ocr)). Without it those pages are skipped.

## Quick Start

### Option A — Local monitoring (recommended)

Install Redis, Prometheus, and Grafana natively, then start the local stack. Full steps are in [grafana/README.md](grafana/README.md).

Quick helper (backend + Redis + Prometheus + Grafana + MLflow):

```powershell
.\run_services.ps1          # start
.\run_services.ps1 -Stop    # stop what it started
```

A service is skipped if another program already uses its port.

Start the frontend as below. Use the app footer or `/monitoring` to open Grafana, Prometheus, MLflow, and Redis logs.

### Option B — Docker monitoring (optional)

```powershell
# or put GRAFANA_ADMIN_PASSWORD=... in a .env file at the project root
$env:GRAFANA_ADMIN_PASSWORD = "choose-a-password"
docker compose up -d
```

Uses `grafana/prometheus.docker.yml` and `grafana/provisioning-docker/`. Do not run this alongside native Prometheus/Grafana on the same ports.

### Backend and frontend

Copy `backend/.env.example` to `backend/.env` and fill it in. All variables are described in [backend/README.md](backend/README.md). Do not commit real API keys.

Install and run the backend:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Do not run `python ingest_all.py` while the backend is running: two processes writing the same index damage it. See [One writer per collection](backend/README.md#one-writer-per-collection).

Install and run the frontend in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the app at:

- Frontend: `http://localhost:3000`
- Backend health: `http://localhost:8000/health`
- Backend OpenAPI docs: `http://localhost:8000/docs`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3001`, user `admin`, password from `GRAFANA_ADMIN_PASSWORD`
- MLflow: `http://localhost:5000`
- Monitoring hub (Redis logs + links): `http://localhost:3000/monitoring`

## Typical Workflow

1. Run `.\run_services.ps1` locally **or** run `docker compose up -d` and start the backend separately.
2. Start the frontend on port `3000`.
3. Register or log in from the frontend.
4. Upload one or more PDFs from the left sidebar or chat input.
5. Wait for ingestion to finish.
6. Ask a question and choose a mode from the right panel.
7. Inspect retrieved chunks, reasoning steps, metrics, notes, reports, and source PDFs.

## Configuration Summary

The backend reads configuration from `backend/config.py` and environment variables loaded from `backend/.env`.

Common backend variables:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_EMBED_MODEL=text-embedding-3-small
FALLBACK_TO_OLLAMA=true
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=llama3
OLLAMA_EMBED_MODEL=nomic-embed-text
TOP_K_DENSE=10
TOP_K_BM25=10
TOP_K_FINAL=5
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
ADMIN_USERNAMES=
FINE_TUNED_CEGID_ENABLED=false
FINE_TUNED_CEGID_MODEL_PATH=
```

The frontend reads:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_GRAFANA_URL=http://localhost:3001/d/rag-metrics-1/rag-system-metrics
NEXT_PUBLIC_PROMETHEUS_URL=http://localhost:9090
NEXT_PUBLIC_MLFLOW_URL=http://localhost:5000
```

When `NEXT_PUBLIC_API_URL` is not set, the frontend uses its Next.js rewrite from `/api/backend/*` to `http://localhost:8000/api/v1/*`.

## Data and Persistence

Backend runtime data lives under `backend/data/`:

| Path | Contents |
| --- | --- |
| `backend/data/rag_system.db` | SQLite database for users, chats, messages, files, reports, notes, feedback, audit trails, and RAG metrics. |
| `backend/data/chroma/` | Persistent ChromaDB vector index. |
| `backend/data/uploads/` | Uploaded PDF files. |
| `backend/data/images/` | Extracted embedded images from PDFs. |
| `backend/data/logs/` | Local backend logs. |
| `backend/data/*.json`, `*.jsonl` | Legacy or auxiliary metadata stores. |

These are local runtime artifacts and are ignored by Git.

## Testing

Backend tests and lint:

```powershell
cd backend
pip install -r requirements-dev.txt
pytest
ruff check .
```

Frontend:

```powershell
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

CI runs the same checks on every push (`.github/workflows/ci.yml`).

There is no dedicated frontend test script in `package.json` at the moment.

## Fine-Tuned Cegid Model

The optional `cegid` mode is backed by the `fine_tuned/` package. That folder contains the PDF-to-dataset pipeline, JSON schemas, prompt engine, QLoRA training script, evaluation reports, and the exported `models/1.0.0/rag_model` package.

### RAG-Fused Architecture

The Cegid mode is **fully integrated with the RAG pipeline**. When a query is routed to `cegid` mode, the system:

1. Runs `hybrid_retrieve()` (dense ChromaDB + BM25, fused with RRF, reranked)
2. Builds the context window via `build_context()` (token-budget aware)
3. Injects the retrieved context into the fine-tuned model's system prompt
4. The model answers **from the uploaded documentation** — not from its training weights alone

Context reduces wrong answers but does not rule them out.

### Enabling the Cegid Mode

**Keep this mode disabled for now.** Model `1.0.0` saw about 6% of its training data and scored 0.42 on a small test: see [fine_tuned/README.md](fine_tuned/README.md). After retraining, set in `backend/.env`:

```env
FINE_TUNED_CEGID_ENABLED=true
FINE_TUNED_CEGID_MODEL_PATH=C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned\models\1.0.0\rag_model\merged
```

See [fine_tuned/README.md](fine_tuned/README.md) for the detailed pipeline and current model status.

## Documentation

- [Backend README](backend/README.md): API, engine, ingestion, storage, metrics, environment variables, and backend operations.
- [Frontend README](frontend/README.md): UI structure, state management, API client, setup, environment, and troubleshooting.
- [Fine-Tuned README](fine_tuned/README.md): Cegid Retail PDF extraction, dataset generation, QLoRA training, evaluation, and backend integration.
- `Rapport/`: LaTeX project report.

## Security Notes

- Keep `backend/.env` and `frontend/.env.local` out of version control.
- Do not paste real API keys into README files, commits, screenshots, or issue reports.
- Login returns a random token that expires after `SESSION_TTL_HOURS`. Use HTTPS if the app is reachable from other machines.
- Documents uploaded by a user are private to that user. Documents without an owner are shared with everyone, and only users in `ADMIN_USERNAMES` can delete them.
- With `LLM_PROVIDER=openai`, questions and document excerpts are sent to OpenAI.
- Uploaded PDFs, extracted images, ChromaDB indexes, and SQLite databases may contain sensitive document content.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Frontend shows backend connection errors | Confirm the backend is running on `http://localhost:8000` and `NEXT_PUBLIC_API_URL` is correct. |
| Upload succeeds but queries find nothing | Confirm ingestion reached `ready`, ChromaDB has chunks, and BM25 rebuilt successfully. |
| OpenAI calls fail | Confirm `OPENAI_API_KEY`, `LLM_PROVIDER=openai`, and model names are valid. |
| Ollama calls fail | Start Ollama and pull both chat and embedding models. |
| Metrics dashboards are empty | Visit `/metrics` on the backend, confirm Prometheus target `localhost:8000` (local) or `host.docker.internal:8000` (Docker), then run a query. |
| PDF OCR is weak | Install Tesseract with English and French and check `tesseract --list-langs`. |
| Answers say "not found" for documents you know are indexed; `/health/ready` is 503 | The vector index is damaged. Rebuild it with `python reingest.py --apply` and set `COLLECTION_NAME=documents_v2`. |
