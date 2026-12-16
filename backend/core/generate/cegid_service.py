"""Run inference with the fine-tuned Cegid model on already retrieved chunks."""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

import config
from core.generate.generator import format_context

_logger = logging.getLogger(__name__)

_FINE_TUNED_DIR = Path(config.BASE_DIR).parent / "fine_tuned"
if str(_FINE_TUNED_DIR) not in sys.path:
    sys.path.insert(0, str(_FINE_TUNED_DIR))

_DEFAULT_MODEL = _FINE_TUNED_DIR / "models" / "1.0.0" / "rag_model" / "merged"

_assistant = None
_lock = threading.Lock()     # one model instance, one generation at a time


def _get_assistant():
    global _assistant
    if _assistant is None:
        # Imported here: it loads torch and transformers, which most installs don't use.
        from assistant import FineTunedCegidAssistant
        path = config.FINE_TUNED_CEGID_MODEL_PATH or str(_DEFAULT_MODEL)
        _assistant = FineTunedCegidAssistant(model_path=path)
        _logger.info("Fine-tuned Cegid assistant initialized from %s", path)
    return _assistant


def run_cegid_model(query: str, history: list[dict], context_chunks: list[dict]) -> str:
    """Return the model's answer, grounded in context_chunks."""
    turns = [{"role": t.get("role", "user"), "content": t.get("content", "")} for t in history]
    with _lock:
        return _get_assistant().generate(
            question=query, history=turns, context=format_context(context_chunks))
