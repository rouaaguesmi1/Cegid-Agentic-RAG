"""Cegid mode: normal retrieval, then the fine-tuned model writes the answer."""
from __future__ import annotations

import config
from core import events
from core.generate.cegid_service import run_cegid_model
from engine.context import RequestContext, build_not_found, build_result, fit_chunks

MODEL_NAME = "cegid-fine-tuned-rag"


def run_cegid(ctx: RequestContext) -> dict:
    chunks = ctx.retrieve(ctx.search_query, top_k=config.TOP_K_FINAL)
    if not chunks:
        # Without documents the model would answer from memory and may invent facts.
        return {**build_not_found(ctx, "cegid"), "_model": MODEL_NAME, "confidence": None}

    used = fit_chunks(chunks, ctx.history)
    events.status("generating")
    with ctx.timed("generation"):
        answer = run_cegid_model(ctx.query, history=ctx.history, context_chunks=used)
    events.emit("token", text=answer)   # the local model does not stream
    return {
        **build_result(ctx, "cegid", answer, used),
        "_model":     MODEL_NAME,
        "confidence": None,          # the model gives no calibrated confidence
        "metadata": {
            "model":           "huggingface",
            "response_source": "Cegid Fine-Tuned Model (RAG-grounded)",
            "rag_grounded":    True,
        },
    }
