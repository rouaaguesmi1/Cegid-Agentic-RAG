# Backend README

The backend is a FastAPI service that powers the RAG Intelligence System. It handles user auth, PDF ingestion, vector indexing, hybrid retrieval, LLM generation, chat persistence, notes, reports, feedback, metrics, explainability, and optional Cegid fine-tuned model routing.

## Entry Points

| File | Purpose |
| --- | --- |
| `main.py` | Creates the FastAPI app, configures CORS, sessions, Prometheus middleware, startup BM25 indexing, health checks, and router registration. |
| `api/routes.py` | Defines the HTTP API under `/api/v1`. |
| `config.py` | Central runtime configuration and data directory setup. |
| `ingest_all.py` | Ingests PDFs already placed in `backend/data/uploads` as shared documents. |
| `reingest.py` | Rebuilds the index into a new collection without touching the live one. |

Run locally:

```powershell
uvicorn main:app --reload --port 8000
```

OpenAPI docs:

```text
http://localhost:8000/docs
```

## Backend Architecture

```mermaid
flowchart TD
    API["api/routes.py"] --> EXEC["engine/executor.py"]
    EXEC --> SEL["engine/modes/selector.py"]
    EXEC --> ROUTER["engine/router.py"]
    ROUTER --> CLASSIC["classic mode"]
    ROUTER --> AGENTIC["agentic mode"]
    ROUTER --> RESEARCH["research mode"]
    ROUTER --> ANALYSIS["analysis mode"]
    ROUTER --> CEGID["cegid wrapper"]
    CLASSIC --> HYBRID["hybrid retrieval"]
    AGENTIC --> HYBRID
    RESEARCH --> HYBRID
    ANALYSIS --> HYBRID
    HYBRID --> DENSE["dense retrieval"]
    HYBRID --> BM25["BM25 retrieval"]
    DENSE --> CHROMA["ChromaDB"]
    CLASSIC --> GEN["generator"]
    AGENTIC --> GEN
    RESEARCH --> GEN
    ANALYSIS --> GEN
    GEN --> PROVIDER["OpenAI or Ollama"]
    EXEC --> OBS["logs and RAG metrics"]
    API --> DB["SQLite database"]
```

## Directory Guide

| Directory | Responsibilities |
| --- | --- |
| `api/` | FastAPI routes, request/response models, auth dependency wiring. |
| `core/auth/` | Registration, login, sessions, password hashing, profile update. |
| `core/embed/` | Embedding generation through OpenAI or Ollama. |
| `core/generate/` | Prompt loading, answer generation, summaries, reports, Cegid service hook. |
| `core/retrieval/` | Dense retrieval, BM25 retrieval, hybrid fusion, reranking. |
| `core/memory/` | Conversation/chat persistence helpers. |
| `core/files/` | File metadata helpers. |
| `core/images/` | Extracted PDF image storage and lookup. |
| `core/language/` | Language detection and translation pipeline. |
| `core/notes/` | Notes CRUD helpers. |
| `core/explainability/` | LIME explanations of the reranker score. |
| `eval/` | Offline retrieval evaluation against reviewed questions. |
| `engine/` | Mode selection, orchestration, execution routing, context building. |
| `ingestion/` | PDF extraction, cleaning, chunking, lifecycle tracking. |
| `infra/` | SQLite database, ChromaDB vector store, cache abstraction. |
| `multimodal/` | OCR, table extraction, speech-to-text, text-to-speech. |
| `observability/` | Request logs, feedback, Prometheus metrics, RAG quality metrics, MLflow helper. |
| `prompts/` | System, RAG, and agent prompt templates. |
| `tools/` | Markdown-to-PDF report/note generation utilities. |
| `tests/` | Pytest coverage for API, cache, metrics, and explainability. |

## Runtime Data

`config.py` creates these folders/files under `backend/data/`:

| Path | Purpose |
| --- | --- |
| `data/rag_system.db` | Main SQLite database. |
| `data/chroma/` | ChromaDB persistent vector collection. |
| `data/uploads/` | Uploaded PDFs. |
| `data/images/` | Extracted PDF images. |
| `data/logs/` | Runtime logs. |
| `data/feedback.jsonl` | Feedback log file used by legacy logging flow. |
| `data/notes.json`, `data/users.json`, `data/files_meta.json` | Auxiliary/legacy metadata files used by some helper modules. |

These files are local state and should not be committed.

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and fill it in. `.env` is ignored by Git.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_PROVIDER` | `openai` | Selects `openai` or `ollama`. |
| `OPENAI_API_KEY` | empty | Required for OpenAI chat, embeddings, STT, and TTS. |
| `OPENAI_CHAT_MODEL` | `gpt-4o-mini` | OpenAI chat model for generation. |
| `OPENAI_EMBED_MODEL` | `text-embedding-3-small` | OpenAI embedding model for dense retrieval. |
| `FALLBACK_TO_OLLAMA` | `true` | If OpenAI generation fails, try Ollama. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama base URL. |
| `OLLAMA_CHAT_MODEL` | `llama3` | Ollama chat model. |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model. |
| `TOP_K_DENSE` | `10` | Dense candidates from ChromaDB. |
| `TOP_K_BM25` | `10` | BM25 candidates from sparse retrieval. |
| `TOP_K_FINAL` | `5` | Final chunks after fusion/rerank. |
| `RRF_K` | `60` | Reciprocal Rank Fusion constant. |
| `MAX_AGENT_STEPS` | `4` | Bounded agent loop depth. |
| `MAX_CONTEXT_TOKENS` | `8000` | Approximate context budget. |
| `MAX_MEMORY_TURNS` | `6` | Conversation turns given to the model. |
| `LLM_TIMEOUT_S` | `60` | Timeout of one LLM call, in seconds. |
| `RERANKER_MODEL` | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` | Multilingual reranker. Downloaded from Hugging Face on first use. |
| `COLLECTION_NAME` | `documents` | ChromaDB collection to search. Change it after `reingest.py --apply`. |
| `SESSION_TTL_HOURS` | `168` | Lifetime of a login token. |
| `ADMIN_USERNAMES` | empty | Comma-separated usernames allowed to manage shared documents. |
| `MAX_UPLOAD_MB` | `100` | Largest accepted PDF. |
| `ALLOW_EXTERNAL_TRANSLATION` | `false` | `true` sends text to Google Translate instead of the configured LLM. |
| `OCR_WORKERS` | CPU cores | Pages read by OCR at the same time. |
| `TESSERACT_CMD` | found automatically | Path to `tesseract.exe` when it is not in a usual place. |
| `RAG_DATA_DIR` | `backend/data` | Where all state is stored. Tests point it to a temporary folder. |
| `REDIS_HOST`, `REDIS_PORT` | `127.0.0.1`, `6379` | Optional cache. |
| `MLFLOW_TRACKING_URI` | root `mlflow.db` | Where runs are tracked. |
| `ALLOWED_ORIGINS` | localhost frontend URLs | CORS origins. |
| `FINE_TUNED_CEGID_ENABLED` | `false` | Enables the fine-tuned route. Keep it off until the model is retrained: see [fine_tuned/README.md](../fine_tuned/README.md). |
| `FINE_TUNED_CEGID_MODEL_PATH` | empty | Path to the HuggingFace model folder used by `FineTunedCegidAssistant`. For the current checkout, use `..\fine_tuned\models\1.0.0\rag_model\merged` from the backend folder, or the equivalent absolute path. |

## Installation

From `backend/`:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run the API:

```powershell
uvicorn main:app --reload --port 8000
```

Health checks:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/health/db
```

## Supporting Infrastructure

Redis, Prometheus, Grafana, and MLflow can run **locally** (recommended) or via Docker. See [grafana/README.md](../grafana/README.md) for full setup.

| Service | Port | Use |
| --- | --- | --- |
| Redis | `6379` | Optional query/embedding cache. Falls back to in-memory cache if unavailable. |
| Prometheus | `9090` | Scrapes FastAPI `/metrics`. Local config: `grafana/prometheus.yml`. |
| Grafana | `3001` | Dashboards from `grafana/provisioning/` (local) or `grafana/provisioning-docker/` (Docker). |
| MLflow UI | `5000` | View runs stored in root `mlflow.db` with artifacts under `mlruns/`. Start with `mlflow ui`. |

**Local Prometheus:**

```powershell
prometheus.exe --config.file="grafana\prometheus.yml"
```

**Docker (optional):**

```powershell
docker compose up -d
```

Local Prometheus scrapes `localhost:8000`; Docker uses `host.docker.internal:8000`. The backend must be running on port `8000`.

Redis logs are read from `logs/redis/redis.log` via `GET /api/v1/monitoring/redis-logs`.

## Authentication Model

`register` and `login` return the user profile plus a random `token`. Send it with every request:

```http
Authorization: Bearer <token>
```

- Tokens expire after `SESSION_TTL_HOURS`. `POST /api/v1/auth/logout` revokes the current one, and changing the password revokes all the others.
- User ids and usernames are no longer accepted as tokens, so everyone has to log in again after upgrading.
- Passwords are hashed with bcrypt. Older SHA-256 hashes still work once and are upgraded at the next login. New passwords need at least 8 characters.

### Shared and owned documents

| Document | Who can read and search it | Who can replace or delete it |
| --- | --- | --- |
| Uploaded by a user | That user | That user |
| Shared (no owner): existing documents and those added by `ingest_all.py` | Every user | Users listed in `ADMIN_USERNAMES` |

Two users cannot use the same file name: the second upload is refused with `409`.

Usernames in `ADMIN_USERNAMES` cannot be registered. Create the account first, then add its name and restart the backend.

## API Reference

Base URL:

```text
http://localhost:8000
```

Versioned API prefix:

```text
/api/v1
```

### Health and Metrics

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | No | Basic API/provider health. |
| `GET` | `/health/db` | No | SQLite health check. |
| `GET` | `/metrics` | No | Prometheus metrics scrape endpoint. |

### Auth and Profile

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/register` | No | Create user with `username`, `password`, optional `display_name`. |
| `POST` | `/api/v1/auth/login` | No | Login with `username`, `password`. Returns a token. |
| `POST` | `/api/v1/auth/logout` | Yes | Revoke the current token. |
| `GET` | `/api/v1/auth/profile/{username}` | Yes | Get current user's profile. |
| `PUT` | `/api/v1/auth/profile` | Yes | Update display name, avatar, or preferences. |
| `POST` | `/api/v1/auth/change-password` | Yes | Change password after validating old password. |

### Query and Chat

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/query` | Yes | Execute a RAG query. |
| `POST` | `/api/v1/session/clear` | Yes | Clear a chat/session history. |
| `POST` | `/api/v1/chats` | Yes | Create a chat record. |
| `GET` | `/api/v1/chats` | Yes | List the user's chats. |
| `GET` | `/api/v1/chats/{chat_id}/messages` | Yes | Read chat messages. |
| `DELETE` | `/api/v1/chats/{chat_id}` | Yes | Delete a chat. |
| `POST` | `/api/v1/suggest` | Yes | Generate follow-up question suggestions. |

Query body:

```json
{
  "query": "What are the installation prerequisites?",
  "mode": "auto",
  "session_id": "chat-id",
  "source_filter": "manual.pdf",
  "output_mode": "answer"
}
```

Allowed query modes:

| Mode | Behavior |
| --- | --- |
| `auto` | Selects Cegid, agentic, or classic based on feature flags and query heuristics. |
| `fast` | Classic RAG with fewer final chunks for lower latency. |
| `classic` | Single-pass retrieve, rerank, generate flow. |
| `agentic` | Bounded multi-step reasoning loop with retrieve/refine/answer actions. |
| `research` | More exhaustive multi-query retrieval before answering. |
| `analysis` | Broad retrieval for cross-document comparison and synthesis. |
| `cegid` | Optional fine-tuned Cegid model path when enabled, otherwise falls back to classic. |

Allowed output modes:

| Output mode | Behavior |
| --- | --- |
| `answer` | Normal chat answer. |
| `summary` | Concise bullet summary. Persisted as a report row. |
| `report` | Structured Markdown report. Persisted as a report row. |

### Uploads, Files, Sources, and Images

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/upload` | Yes | Upload and ingest a PDF. |
| `GET` | `/api/v1/upload/status/{filename}` | Yes | Read ingestion status for a file. |
| `GET` | `/api/v1/upload/all` | Yes | Read all ingestion states. |
| `GET` | `/api/v1/files` | Yes | List current user's file metadata. |
| `GET` | `/api/v1/files/{filename}/download` | Yes | Download original PDF. |
| `DELETE` | `/api/v1/files/{filename}` | Yes | Delete PDF, metadata, Chroma chunks, and extracted images. |
| `GET` | `/api/v1/files/{filename}/images` | Yes | List extracted images, optionally filtered by `pages=1,2`. |
| `GET` | `/api/v1/images/{image_id}` | Yes | Serve extracted image PNG. |
| `GET` | `/api/v1/sources` | Yes | List indexed source files from ChromaDB. |
| `DELETE` | `/api/v1/sources/{source_name}` | Yes | Delete chunks by source and rebuild BM25. |

### Notes and Reports

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/notes` | Yes | List notes for current user. |
| `POST` | `/api/v1/notes` | Yes | Create a note. |
| `PUT` | `/api/v1/notes/{note_id}` | Yes | Update note title/content. |
| `DELETE` | `/api/v1/notes/{note_id}` | Yes | Delete a note. |
| `GET` | `/api/v1/notes/{note_id}/pdf` | Yes | Render note as PDF. |
| `GET` | `/api/v1/reports` | Yes | List generated summaries/reports, optionally by `chat_id`. |
| `GET` | `/api/v1/reports/{report_id}/pdf` | Yes | Render report as PDF. |

### Voice, Translation, Feedback, Explainability, Help

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/voice/stt` | Yes | Transcribe uploaded audio with OpenAI STT. |
| `POST` | `/api/v1/voice/tts` | Yes | Generate audio from text with OpenAI TTS. |
| `POST` | `/api/v1/translate` | Yes | Translate text to `en` or `fr`. |
| `POST` | `/api/v1/feedback` | Yes | Log `up` or `down` feedback for a response. |
| `GET` | `/api/v1/stats` | Yes | Collection stats and cache size. |
| `GET` | `/api/v1/metrics` | Yes | Aggregate live metrics for the current user, plus the latest offline evaluation. |
| `GET` | `/api/v1/metrics/history` | Yes | Recent RAG metric rows. |
| `GET` | `/api/v1/metrics/sessions` | Yes | Session-level metric history. |
| `GET` | `/api/v1/explain/{request_id}` | Yes | LIME explanation of the reranker score. `type=shap` returns `501`. |
| `GET` | `/api/v1/help/overview` | No | Help metadata. |
| `POST` | `/api/v1/help/ticket` | Yes | Submit in-memory support ticket. |
| `GET` | `/api/v1/help/tickets/{user_id}` | Yes | List in-memory support tickets by user id. |

## Ingestion Pipeline

`ingestion/pipeline.py` reads each page with PyMuPDF (tables, then the text outside them), falls back to pdfplumber and then Unstructured for files PyMuPDF cannot read, runs OCR on pages that show content but hold no text, cleans and chunks the text, embeds the chunks, stores them in ChromaDB and rebuilds the BM25 index. Each chunk is embedded with its document name and section title in front of it; the stored text stays as written.

### OCR

Scanned pages, and pages whose letters are drawn as vector shapes, are read with Tesseract in English and French. Without Tesseract those pages are skipped and listed in the ingestion report.

1. Install Tesseract 5 (Windows builds: <https://github.com/UB-Mannheim/tesseract/wiki>, or the release archive). The backend finds it on `PATH`, in `%LOCALAPPDATA%\Programs\Tesseract-OCR`, in `Program Files`, or at the path in `TESSERACT_CMD`.
2. Add `fra.traineddata` from <https://github.com/tesseract-ocr/tessdata> to its `tessdata` folder if it is missing.
3. Check it: `tesseract --list-langs` must show `eng` and `fra`.

OCR is slow (about 3 seconds a page on 8 cores). `OCR_WORKERS` sets how many pages are read at once; it defaults to the number of CPU cores.

### One writer per collection

Two processes writing the same ChromaDB collection at the same time corrupt its vectors: the rows are still counted, but most of them can no longer be read, and dense search fails with `Error finding id`. A process that writes now holds a lock (`data/chroma/.writer-<collection>.lock`) until it exits, and a second writer stops with `WriterConflict`. In practice:

- Do not run `ingest_all.py` while the backend runs. Stop the backend, ingest, then start it again.
- `reingest.py` writes a different collection, so it can run while the backend serves the old one.
- `GET /health/ready` reads back a sample of vectors and answers 503 when some are unreadable. Rebuild the index with `reingest.py` if it does.

Ingest PDFs placed in `data/uploads/` as shared documents:

```powershell
python ingest_all.py
```

### Rebuilding the index

Documents indexed by older versions lost paragraphs and some text. Rebuild them into a new collection while the app keeps using the old one:

```powershell
python reingest.py            # dry run: chunk statistics and cost estimate, nothing is sent
python reingest.py --apply    # builds documents_v2 (paid embedding calls with OpenAI)
```

The dry run also extracts every file (with OCR, which can take an hour or more on large scanned documents) and caches the result in `data/reingest_cache/`, so `--apply` does not read the PDFs again. Options: `--workers N` (files read in parallel), `--file NAME`, `--limit N`, `--collection NAME`.

`--apply` can be interrupted and run again. It then reads every vector of the new collection back. When it reports that the new collection is complete and readable, set `COLLECTION_NAME=documents_v2` in `.env` and restart the backend. Set it back to `documents` to undo.

## Retrieval and Generation

Classic retrieval uses:

1. `dense_retrieve`: embeds the query and searches ChromaDB.
2. `bm25_search`: searches the in-memory BM25 index.
3. `reciprocal_rank_fusion`: combines dense and sparse rankings.
4. `rerank`: reranks the fused candidates.
5. `build_context`: combines selected chunks with recent chat history.
6. `generate`: sends grounded context to OpenAI or Ollama.

If no chunks are found, classic/agent modes return a no-relevant-information fallback instead of generating unsupported text.

## Observability

The backend tracks:

- Prometheus request metrics through `/metrics`.
- Live query metrics in SQLite (`rag_metrics` table).
- Query/response logs through `observability/logger.py`.
- Feedback through `/api/v1/feedback`.
- Aggregates through `/api/v1/metrics`, `/metrics/history`, and `/metrics/sessions`.
- LIME explanations of the reranker through `/api/v1/explain/{request_id}`.
- MLflow runs, written by a background thread and without the question text.

Grafana and Prometheus provisioning live under the root `grafana/` directory.

### What the numbers mean

| Metric | Meaning |
| --- | --- |
| `avg_similarity`, `avg_top_similarity` | Normalized relevance score of the chunks used. It is the system's own opinion, not correctness. |
| `avg_grounding` | Share of the answer's words that occur in the retrieved text. A proxy: correct paraphrases and answers in another language score low. |
| `not_found_rate` | Share of questions where no answer was found in the documents. |
| `evaluation` | Precision, recall, MRR and hit rate from the last offline evaluation, or `null`. |
| Tokens and cost | Estimates from text length. They exclude prompts and intermediate agent steps. |

Precision and recall are not reported for live queries, because nobody has marked which documents are relevant. A value is `null` when it was not measured. Grounding and similarity are `null` for queries logged before this change, because the old values used a different scale.

## Evaluation

1. Draft questions from your own documents. Nothing is sent anywhere unless you add `--use-llm`:

   ```powershell
   python eval/draft_questions.py --count 40
   ```

2. Review each row of `data/eval/questions_draft.jsonl`: write or fix the question, check the `relevant` sources and pages, then set `"reviewed": true`. Add real user questions too. `eval/questions.template.jsonl` shows the format.

3. Run the evaluation. It embeds each question, which is a very small paid call with OpenAI:

   ```powershell
   python eval/run_eval.py data/eval/questions_draft.jsonl
   ```

Compare two indexes with `--collection documents_v2`. Add `--no-latest` so that the dashboard keeps showing the live index. Reports are saved in `data/eval/`.

## Tests

Run all backend tests:

```powershell
cd backend
pytest
```

Useful focused runs:

```powershell
pytest tests/test_api.py
pytest tests/test_cache.py
pytest tests/test_rag.py
pytest tests/test_explainability.py
```

`tests/conftest.py` gives every run a temporary data folder, a fake API key and no Redis, so tests do not touch real data.

## Common Issues

| Problem | Likely Cause | Fix |
| --- | --- | --- |
| `No viable provider` | Missing `OPENAI_API_KEY`, wrong `LLM_PROVIDER`, or Ollama not running. | Set provider variables and restart backend. |
| Queries return no chunks | No PDFs ingested, ChromaDB empty, or source filter too narrow. | Upload a PDF, wait for `ready`, check `/api/v1/stats`. |
| Frontend gets 401 | Missing, expired or revoked token. | Log in again. |
| PDF upload fails | Non-PDF file or ingestion dependency issue. | Upload only `.pdf`; check backend terminal logs. |
| OCR misses content | Tesseract not installed or image PDF quality is low. | Install Tesseract with English and French (see OCR above). |
| `Error finding id` in the logs, dense search returns nothing, `/health/ready` is 503 | Vectors were damaged by two processes writing the same collection. | Rebuild with `reingest.py --apply` and switch `COLLECTION_NAME`. |
| `WriterConflict` | Another process (backend or `ingest_all.py`) is writing this collection. | Stop the other process, then retry. |
| Grafana is empty | Prometheus is not scraping backend. | Confirm backend is on port `8000` and Prometheus target is up. |

## Production Hardening Checklist

- Serve the API over HTTPS only: bearer tokens are readable on plain HTTP.
- Use a managed database instead of local SQLite for multi-user production.
- Move ChromaDB to a managed/persistent deployment strategy.
- Store secrets in a secret manager.
- Add rate limits on the endpoints that call paid APIs.
- Keep `/metrics` and `/health` unreachable from outside: they need no token.
- Add frontend tests and API contract tests.
