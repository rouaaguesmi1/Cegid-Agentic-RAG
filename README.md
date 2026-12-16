# Cegid Agentic RAG

An AI assistant for Cegid Retail documentation. You ask a question in English or French, and it answers from your PDFs. Each claim cites the document and page it came from. When the documents don't contain the answer, it says so instead of guessing.

The stack is FastAPI, Next.js, ChromaDB, BM25, a cross-encoder reranker, OpenAI or Ollama, and Redis, Prometheus, Grafana and MLflow for monitoring.

![Asking a question: the answer streams in with page-level citations, then sources, metrics and follow-up questions appear](docs/media/demo-ask-stream.gif)

## What it does

- **Answers with citations.** Every key claim names its source, for example `(Cegid Retail Live Store Functional Documentation, p. 5)`. Click a source under the answer to open the PDF at that page.
- **Hybrid retrieval.** Dense vector search and BM25 keyword search are fused with Reciprocal Rank Fusion, then reranked by a multilingual cross-encoder.
- **Seven answer modes.** Options range from a quick single search to a multi-step agent that plans, searches again and checks its evidence. Auto picks one for you.
- **Bilingual.** Ask in French or English and get the answer in the same language, whatever language the documents are in.
- **Says when it doesn't know.** Off-topic questions get "I could not find relevant information" instead of an invented answer.
- **A full workspace.** Chat history, generated reports and summaries with PDF export, notes, a document manager, voice input and read-aloud.
- **Observable.** Each answer shows timing, grounding and source scores. Prometheus, Grafana and MLflow track the whole system.

## Tour

All screenshots come from the running app with the Cegid knowledge base loaded (68 PDFs, 14,015 indexed chunks).

### Grounded answers you can check

The answer cites the page behind each claim. The right panel shows how the answer was produced: mode, retrieval and generation time, best source match, and grounding, the share of answer words found in the sources.

![A grounded answer with citations, sources used, extracted images, and the metrics panel](docs/media/03-grounded-answer.png)

Open **View chunks** to read the exact passages the model was given, with their relevance scores:

![Retrieved chunks with source, page and relevance score](docs/media/04-source-chunks.png)

### Deep Think: multi-step reasoning

For comparisons and questions that span documents, **Deep Think** plans its searches, runs more when the evidence is incomplete, and only then writes the answer. Each step is shown under **Reasoning**.

![Deep Think comparing the Vertex and Avalara tax connectors, with the agent's search steps](docs/media/demo-deep-think.gif)

![Finished Deep Think answer with structured comparison and four reasoning steps](docs/media/05-deep-think-reasoning.png)

### French in, French out

Auto mode detects the language and answers in it. Product and menu names keep their original spelling.

![A French question about the 2026 electronic invoicing reform answered in French with citations](docs/media/06-french-answer.png)

### It says when it doesn't know

A question the documents can't answer is refused rather than answered from the model's general knowledge:

![An off-topic question gets "I could not find relevant information in the available documents."](docs/media/07-out-of-scope-refusal.png)

### Reports and summaries

Turn a conversation into a structured report with an executive summary, key findings and citations. Each one is versioned and can be downloaded as a PDF.

![A generated report on Data Streaming Y2](docs/media/08-report.png)

### Notes, documents and help

| Notes (exportable to PDF) | Document manager |
| --- | --- |
| ![Notes modal](docs/media/09-notes.png) | ![Document manager listing indexed PDFs with chunk and page counts](docs/media/10-documents.png) |

| Sign in | Help and support tickets |
| --- | --- |
| ![Login screen](docs/media/01-login.png) | ![Help modal with overview, how it works, contact and tickets](docs/media/11-help.png) |

### Monitoring

The `/monitoring` page summarizes system health, knowledge-base size, latency and grounding trends, and per-session telemetry. It also links to Grafana, Prometheus and MLflow.

![Infrastructure monitoring page](docs/media/12-monitoring.png)

The provisioned Grafana dashboard covers queries per mode (answered and not found), latency, retrieval vs. generation time, token usage, grounding and retrieval score per mode, cache hits, and Redis and MLflow status:

![Grafana RAG dashboard](docs/media/13-grafana.png)

## Answer modes

| Mode | In the UI | What it does | Typical time* |
| --- | --- | --- | --- |
| `auto` | Auto | Picks a mode from the question. | depends |
| `fast` | Fast | One search, small context. | 2–8 s |
| `classic` | Accurate | One search, reranked top 5. The default for factual questions. | 2–7 s |
| `agentic` | Deep Think | Plans, searches several times, checks the evidence. Best for comparisons. | 10–30 s |
| `research` | Research | Many search queries, wide context. | 20–35 s |
| `analysis` | Analysis | Wide retrieval with a cross-document synthesis prompt. | 5–10 s |
| `cegid` | Cegid Expert | Fine-tuned model on top of the same retrieval. Off by default, see [below](#fine-tuned-cegid-model). | — |

\*Measured with `gpt-4o-mini` on this knowledge base. The first question after a backend start takes longer (about 15 s) while the reranker loads. A question repeated by the same user with no chat history is answered from the cache in about 2 s.

Each mode can also produce a **summary** or a **report** instead of an answer (`output_mode`). Answers stream token by token over Server-Sent Events (`/api/v1/query/stream`).

## Architecture

```mermaid
flowchart LR
    U["User"] --> FE["Next.js frontend"]
    FE -->|/api/backend proxy or NEXT_PUBLIC_API_URL| API["FastAPI backend"]
    API --> AUTH["SQLite: users, chats, notes, reports, metrics"]
    API --> ING["PDF ingestion"]
    ING --> OCR["Text, tables, OCR, images"]
    ING --> EMB["Embeddings"]
    EMB --> CHROMA["ChromaDB vector store"]
    API --> EX["engine/executor.py<br/>(mode selection, cache, routing)"]
    EX --> RET["Hybrid retrieval:<br/>dense + BM25 → RRF → cross-encoder"]
    RET --> GEN["LLM: OpenAI or Ollama"]
    RET --> CEGID["Fine-tuned Cegid model<br/>(optional, RAG-grounded)"]
    GEN --> API
    CEGID --> API
    API --> MET["Metrics, logs, feedback"]
    MET --> PROM["Prometheus → Grafana"]
    MET --> MLF["MLflow"]
```

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI service, RAG engine and modes, ingestion, auth, persistence, metrics, PDF and report tools. |
| `frontend/` | Next.js chat workspace: upload, sources, reports, notes, profile, monitoring. |
| `fine_tuned/` | Cegid Retail fine-tuning pipeline, dataset, evaluation reports and the optional model package. |
| `grafana/` | Prometheus scrape config and Grafana provisioning and dashboard (local and Docker variants). |
| `scripts/`, `run_services.ps1` | Start and stop the local backend and monitoring stack. |
| `docs/media/` | Screenshots and GIFs used in this README. |
| `Rapport/` | LaTeX project report. |

## Quick start

### Requirements

- Python 3.12 and Node.js 20+.
- An LLM provider: an OpenAI API key, or a local [Ollama](https://ollama.com) with a chat model and an embedding model pulled.
- Optional: Tesseract 5 with English and French, to read scanned pages (see [backend/README.md](backend/README.md#ocr)). Without it those pages are skipped.
- Optional: Redis, Prometheus, Grafana and MLflow, installed natively or run with Docker.

### 1. Configure

Copy `backend/.env.example` to `backend/.env` and fill it in. Every variable is described in [backend/README.md](backend/README.md). Never commit real API keys.

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_EMBED_MODEL=text-embedding-3-small
```

### 2. Start the backend and monitoring

**Windows, native services (recommended):** this starts the backend, Redis, Prometheus, Grafana and MLflow. A service is skipped if its port is already in use. Setup steps are in [grafana/README.md](grafana/README.md).

```powershell
.\run_services.ps1          # start
.\run_services.ps1 -Stop    # stop what it started
```

**Backend only:**

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

**Docker monitoring (optional):** don't run it alongside native Prometheus or Grafana on the same ports.

```powershell
$env:GRAFANA_ADMIN_PASSWORD = "choose-a-password"   # or put it in .env at the project root
docker compose up -d
```

### 3. Start the frontend

```powershell
cd frontend
npm install
npm run dev
```

### 4. Use it

1. Open http://localhost:3000, sign up, and log in.
2. Drop PDFs into **Sources** in the left sidebar and wait for them to show `ready`.
3. Pick a mode in the right panel and ask a question.

| Service | URL |
| --- | --- |
| App | http://localhost:3000 |
| Monitoring hub | http://localhost:3000/monitoring |
| Backend health / readiness | http://localhost:8000/health, http://localhost:8000/health/ready |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3001 (user `admin`, password from `GRAFANA_ADMIN_PASSWORD`) |
| MLflow | http://localhost:5000 |

To index a folder of PDFs in bulk, stop the backend first, then run `python ingest_all.py`. Two processes writing the same index damage it: see [One writer per collection](backend/README.md#one-writer-per-collection).

## Tested scenarios

Every feature in this README was exercised end to end against the running stack on 17 December 2026, through the API and in the browser. Results:

| Area | Scenario | Result |
| --- | --- | --- |
| Answering | Accurate, Fast, Deep Think, Research, Analysis and Auto modes | Grounded, cited answers |
| | Streaming over SSE | Status and token events, then the final answer |
| | French question in Auto mode | Answered in French with citations |
| | Off-topic question | Refused with "not found" |
| | Same question asked again (new chat, same user) | Served from cache in about 2 s |
| Outputs | Summary and full report, PDF export of reports and notes | Generated and valid PDFs |
| Workspace | Sign up and login, chats, notes CRUD, feedback, follow-up suggestions, translation, text-to-speech, support tickets | Working |
| Explainability | LIME attribution for the reranker (`/explain/{id}`) | Working |
| Monitoring | `/health/ready`, `/system/health`, metrics history and sessions, Prometheus, Grafana, MLflow | Working |

What the tests showed about usage:

- **Pick Deep Think for "what changed between versions" questions.** Release notes are often tables. A single search can retrieve the right documents and still not hold enough text to compare them, in which case Accurate and Analysis answer "not found". Deep Think searches again and usually gets there.
- **Grounding is a word-overlap estimate, not a fact check.** Use the citations to verify important answers.

## Configuration

The backend reads `backend/config.py`, overridden by environment variables from `backend/.env`.

```env
LLM_PROVIDER=openai              # openai | ollama
FALLBACK_TO_OLLAMA=false
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=llama3
OLLAMA_EMBED_MODEL=nomic-embed-text
COLLECTION_NAME=documents        # ChromaDB collection to search
TOP_K_DENSE=10
TOP_K_BM25=10
TOP_K_FINAL=5
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
ADMIN_USERNAMES=                 # can delete shared documents and read Redis logs
FINE_TUNED_CEGID_ENABLED=false
FINE_TUNED_CEGID_MODEL_PATH=
```

The frontend reads `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_GRAFANA_URL=http://localhost:3001/d/rag-metrics-1/rag-system-metrics
NEXT_PUBLIC_PROMETHEUS_URL=http://localhost:9090
NEXT_PUBLIC_MLFLOW_URL=http://localhost:5000
```

Without `NEXT_PUBLIC_API_URL`, the frontend proxies `/api/backend/*` to `http://localhost:8000/api/v1/*`.

## Data and persistence

Runtime data lives in `backend/data/` and is ignored by Git. It can contain sensitive document content.

| Path | Contents |
| --- | --- |
| `rag_system.db` | SQLite: users, sessions, chats, messages, files, reports, notes, feedback, audit trails, RAG metrics, tickets. |
| `chroma/` | Persistent ChromaDB vector index. |
| `uploads/` | Uploaded PDFs. |
| `images/` | Images extracted from PDFs. |
| `reingest_cache/` | Cached extraction results for `reingest.py`. |

## Testing

```powershell
# backend
cd backend
pip install -r requirements-dev.txt
pytest
ruff check .

# frontend
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

CI runs the same checks on every push ([.github/workflows/ci.yml](.github/workflows/ci.yml)). Offline retrieval evaluation is in [backend/eval/](backend/eval/).

## Fine-tuned Cegid model

The optional `cegid` mode is backed by [fine_tuned/](fine_tuned/): the PDF-to-dataset pipeline, QLoRA training, evaluation reports and the exported model. It is **RAG-grounded**: the same hybrid retrieval runs first, and the retrieved context goes into the fine-tuned model's prompt, so it answers from your documents and not only from its training weights.

**Keep this mode disabled for now.** Model `1.0.0` saw about 6% of its training data and scored 0.42 on a small test (see [fine_tuned/README.md](fine_tuned/README.md)). While it is disabled, choosing Cegid Expert falls back to classic mode. The API response includes a `notice` saying so, but the UI does not show it yet. After retraining, enable it in `backend/.env`:

```env
FINE_TUNED_CEGID_ENABLED=true
FINE_TUNED_CEGID_MODEL_PATH=<path to>\fine_tuned\models\1.0.0\rag_model\merged
```

## Security notes

- Keep `backend/.env` and `frontend/.env.local` out of version control. Never put real keys in READMEs, commits or screenshots.
- Login returns a random session token that expires after `SESSION_TTL_HOURS`. Use HTTPS if the app is reachable from other machines.
- Documents a user uploads are private to that user. Documents without an owner are shared with everyone, and only users in `ADMIN_USERNAMES` can delete them.
- With `LLM_PROVIDER=openai`, questions and document excerpts are sent to OpenAI. Use Ollama to keep everything local.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Frontend shows connection errors | The backend is running on `http://localhost:8000` and `NEXT_PUBLIC_API_URL` is correct. |
| `/health/ready` returns 503 with `unreadable_in_sample` > 0, answers are weak or "not found" for indexed topics, or some questions fail with "could not be answered" | The vector index is damaged and dense search fails, leaving BM25 only. Stop writers, run `python reingest.py` (dry run with a cost estimate), then `python reingest.py --apply`, set `COLLECTION_NAME=documents_v2` in `backend/.env` and restart. The old collection is left untouched, so you can switch back. |
| Upload succeeds but queries find nothing | Ingestion reached `ready`, ChromaDB has chunks, and BM25 rebuilt. |
| OpenAI calls fail | `OPENAI_API_KEY`, `LLM_PROVIDER=openai` and the model names. |
| Ollama calls fail | Ollama is running and both the chat and embedding models are pulled. |
| Grafana dashboards are empty | `http://localhost:8000/metrics` responds, the Prometheus target is `localhost:8000` (local) or `host.docker.internal:8000` (Docker), and at least one question has been asked. |
| OCR is weak | Tesseract has English and French: `tesseract --list-langs`. |

## Documentation

- [Backend README](backend/README.md): API, engine, ingestion, storage, metrics, environment variables, operations.
- [Frontend README](frontend/README.md): UI structure, state, API client, setup, troubleshooting.
- [Fine-tuned README](fine_tuned/README.md): Cegid dataset generation, QLoRA training, evaluation, integration.
- [Grafana README](grafana/README.md): native monitoring setup.
- `Rapport/`: LaTeX project report.
