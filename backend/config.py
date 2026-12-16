"""
Central configuration — OpenAI primary, Ollama fallback. Grok removed.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR  = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
# RAG_DATA_DIR lets tests (and deployments) keep state away from backend/data.
DATA_DIR  = Path(os.getenv("RAG_DATA_DIR") or BASE_DIR / "data").resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
REDIS_LOG_PATH = Path(os.getenv("REDIS_LOG_PATH", PROJECT_ROOT / "logs" / "redis" / "redis.log"))
MLFLOW_DB_PATH = PROJECT_ROOT / "mlflow.db"
MLFLOW_ARTIFACT_ROOT = Path(os.getenv("MLFLOW_ARTIFACT_ROOT", PROJECT_ROOT / "mlruns"))
MLFLOW_ARTIFACT_ROOT.mkdir(exist_ok=True)
MLFLOW_TRACKING_URI: str = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{MLFLOW_DB_PATH.as_posix()}")
MLFLOW_EXPERIMENT_NAME: str = os.getenv("MLFLOW_EXPERIMENT_NAME", "RAG_Intelligence_System")
CHROMA_DIR = DATA_DIR / "chroma";     CHROMA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR = DATA_DIR / "uploads";    UPLOAD_DIR.mkdir(exist_ok=True)
FEEDBACK_FILE = DATA_DIR / "feedback.jsonl"
LOGS_DIR  = DATA_DIR / "logs";        LOGS_DIR.mkdir(exist_ok=True)
NOTES_FILE = DATA_DIR / "notes.json"
USERS_FILE = DATA_DIR / "users.json"
FILES_META = DATA_DIR / "files_meta.json"
IMAGES_DIR = DATA_DIR / "images";     IMAGES_DIR.mkdir(exist_ok=True)
IMAGES_META = DATA_DIR / "images_meta.json"

# ── LLM provider: openai | ollama  (Grok removed) ─────────────────
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai")

OPENAI_API_KEY: str     = os.getenv("OPENAI_API_KEY", "")
OPENAI_CHAT_MODEL: str  = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
OPENAI_EMBED_MODEL: str = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")
OPENAI_STT_MODEL: str   = "whisper-1"      # cheapest viable STT
OPENAI_TTS_MODEL: str   = "tts-1"          # cheapest viable TTS
OPENAI_TTS_VOICE: str   = "alloy"

OLLAMA_BASE_URL: str    = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_CHAT_MODEL: str  = os.getenv("OLLAMA_CHAT_MODEL", "llama3")
OLLAMA_EMBED_MODEL: str = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

# ── Deterministic fallback: OpenAI → Ollama ────────────────────────
FALLBACK_TO_OLLAMA: bool = os.getenv("FALLBACK_TO_OLLAMA", "true").lower() == "true"

# ── Retrieval ──────────────────────────────────────────────────────
TOP_K_DENSE: int  = int(os.getenv("TOP_K_DENSE", 10))
TOP_K_BM25: int   = int(os.getenv("TOP_K_BM25", 10))
TOP_K_FINAL: int  = int(os.getenv("TOP_K_FINAL", 5))
RRF_K: int        = int(os.getenv("RRF_K", 60))

# ── Agentic ────────────────────────────────────────────────────────
MAX_AGENT_STEPS: int = int(os.getenv("MAX_AGENT_STEPS", 4))

# ── Context ────────────────────────────────────────────────────────
MAX_CONTEXT_TOKENS: int = int(os.getenv("MAX_CONTEXT_TOKENS", 8000))
MAX_MEMORY_TURNS: int   = int(os.getenv("MAX_MEMORY_TURNS", 6))

# ── Chunking ───────────────────────────────────────────────────────
CHUNK_MIN: int     = 200
CHUNK_MAX: int     = 800
CHUNK_OVERLAP: int = 80

# ── Collections ────────────────────────────────────────────────────
COLLECTION_NAME: str = os.getenv("COLLECTION_NAME", "documents")

# ── CORS ───────────────────────────────────────────────────────────
ALLOWED_ORIGINS: list[str] = os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",")

# ── Auth & uploads ─────────────────────────────────────────────────
SESSION_TTL_HOURS: int = int(os.getenv("SESSION_TTL_HOURS", 168))
# Admins may delete shared documents (those without an owner).
ADMIN_USERNAMES: set[str] = {
    u.strip().lower() for u in os.getenv("ADMIN_USERNAMES", "").split(",") if u.strip()
}
MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", 100))

# ── Reranking & translation ────────────────────────────────────────
# Multilingual: the corpus is English and French.
RERANKER_MODEL: str = os.getenv("RERANKER_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")
# Load the reranker in the background at startup instead of on the first question.
WARM_RERANKER: bool = os.getenv("WARM_RERANKER", "true").lower() == "true"
# Off by default: Google Translate would receive user text.
ALLOW_EXTERNAL_TRANSLATION: bool = os.getenv("ALLOW_EXTERNAL_TRANSLATION", "false").lower() == "true"
LLM_TIMEOUT_S: float = float(os.getenv("LLM_TIMEOUT_S", 60))

# ── Language ───────────────────────────────────────────────────────
SUPPORTED_LANGUAGES = ["en", "fr"]
DEFAULT_LANGUAGE    = "en"

# ── Fine-Tuned Cegid Model ───────────────────────────────────────────
FINE_TUNED_CEGID_ENABLED: bool = os.getenv("FINE_TUNED_CEGID_ENABLED", "false").lower() == "true"
# Single canonical path — no hidden env-based model switching
FINE_TUNED_CEGID_MODEL_PATH: str = os.getenv("FINE_TUNED_CEGID_MODEL_PATH", "")
