"""Single-pass modes: one search, one generation (classic, fast, analysis)."""
from __future__ import annotations

import config
from engine.context import RequestContext, build_not_found, build_result

_ANALYSIS = (
    "Write a detailed comparative analysis: synthesize across the sources and point out "
    "agreements, contradictions and patterns, citing each source."
)


def _single_pass(ctx: RequestContext, mode: str, top_k: int, instruction: str = "") -> dict:
    chunks = ctx.retrieve(ctx.search_query, top_k=top_k)
    if not chunks:
        return build_not_found(ctx, mode)
    answer, used = ctx.write_answer(chunks, instruction)
    return build_result(ctx, mode, answer, used)


def run_classic(ctx: RequestContext) -> dict:
    return _single_pass(ctx, "classic", config.TOP_K_FINAL)


def run_fast(ctx: RequestContext) -> dict:
    return _single_pass(ctx, "fast", max(2, config.TOP_K_FINAL // 2))


def run_analysis(ctx: RequestContext) -> dict:
    """Broader retrieval for cross-document comparison."""
    return _single_pass(ctx, "analysis", config.TOP_K_FINAL * 2, _ANALYSIS)
