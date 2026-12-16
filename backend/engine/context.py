"""Per-request state shared by all answer modes, and context-window budgeting."""
from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Optional

import config
from core import events
from core.generate import generator
from core.language.translator import detect_language as _detect_language
from core.retrieval.scoring import serialize_chunks


def detect_language(text: str) -> str:
    return _detect_language(text)


def estimate_tokens(text: str) -> int:
    """Rough estimate: ~3.5 characters per token across English and French."""
    return int(len(text) / 3.5) + 1


def fit_chunks(
    chunks: list[dict],
    history: list[dict],
    max_tokens: int = config.MAX_CONTEXT_TOKENS,
) -> list[dict]:
    """Keep the best chunks (input order) that fit the budget left by the history."""
    remaining = max_tokens - estimate_tokens(generator.format_history(history))
    selected = []
    for chunk in chunks:
        cost = estimate_tokens(chunk["text"]) + 30      # 30: source header
        if cost > remaining:
            max_chars = int((remaining - 30) * 3.5)
            if max_chars > 200:
                selected.append({**chunk, "text": chunk["text"][:max_chars] + "…"})
            break
        selected.append(chunk)
        remaining -= cost
    return selected


@dataclass
class RequestContext:
    """One question on its way through retrieval and generation."""
    query: str                      # as typed by the user
    search_query: str               # standalone version, used for retrieval
    language: str = "en"
    history: list[dict] = field(default_factory=list)
    metadata_filter: Optional[dict] = None
    output_mode: str = "answer"
    retrieval_ms: float = 0.0
    generation_ms: float = 0.0

    @contextmanager
    def timed(self, phase: str):
        """Add the elapsed time to `retrieval_ms` or `generation_ms`."""
        start = time.perf_counter()
        try:
            yield
        finally:
            attr = f"{phase}_ms"
            setattr(self, attr, getattr(self, attr) + (time.perf_counter() - start) * 1000)

    def retrieve(self, query: str, top_k: int, stage: str = "retrieving") -> list[dict]:
        """The only way modes search, so the access filter is always applied."""
        events.status(stage, query)
        # Imported here: ingestion uses detect_language from this module and
        # hybrid pulls in the embedding and vector-store stack.
        from core.retrieval import hybrid
        with self.timed("retrieval"):
            return hybrid.hybrid_retrieve(query, top_k=top_k, metadata_filter=self.metadata_filter)

    def write_answer(self, chunks: list[dict], instruction: str = "") -> tuple[str, list[dict]]:
        """Generate the requested output. Returns (answer, chunks given to the model)."""
        selected = fit_chunks(chunks, self.history)
        events.status("generating")
        with self.timed("generation"):
            if self.output_mode == "summary":
                text = generator.generate_summary(
                    self.search_query, selected, self.history, language=self.language)
            elif self.output_mode == "report":
                text = generator.generate_report(
                    self.search_query, selected, self.history, language=self.language)
            else:
                text = generator.generate(
                    self.query, selected, self.history,
                    language=self.language, instruction=instruction)
        return text, selected


def build_result(
    ctx: RequestContext, mode: str, answer: str, chunks: list[dict],
    steps: Optional[list[dict]] = None,
) -> dict:
    """
    Response shared by every mode. `_context_chunks` holds the full chunks for
    metrics; the executor removes it before the result is cached or returned.
    """
    from observability.metrics import grounding_score
    serialized = serialize_chunks(chunks)
    return {
        "answer":                answer,
        "chunks":                serialized,
        "language":              ctx.language,
        "mode":                  mode,
        "output_mode":           ctx.output_mode,
        "retrieval_latency_ms":  ctx.retrieval_ms,
        "generation_latency_ms": ctx.generation_ms,
        "steps":                 steps or [],
        "retrieved_chunk_count": len(serialized),
        "grounding_score":       round(grounding_score(answer, chunks), 4) if chunks else 0.0,
        "not_found":             not chunks or generator.is_not_found(answer),
        "_context_chunks":       chunks,
    }


def build_not_found(ctx: RequestContext, mode: str, steps: Optional[list[dict]] = None) -> dict:
    """Nothing retrieved: say so instead of letting a model guess."""
    return build_result(ctx, mode, generator.not_found_message(ctx.language), [], steps)
