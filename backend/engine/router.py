"""Dispatch a request to its mode handler. Mode selection happens in modes/selector.py."""
from __future__ import annotations

from engine.cegid_wrapper import run_cegid
from engine.context import RequestContext
from engine.modes.agentic import run_agentic, run_research
from engine.modes.classic import run_analysis, run_classic, run_fast

_HANDLERS = {
    "classic":  run_classic,
    "fast":     run_fast,
    "analysis": run_analysis,
    "agentic":  run_agentic,
    "research": run_research,
    "cegid":    run_cegid,
}
VALID_MODES = frozenset(_HANDLERS)


def route(ctx: RequestContext, mode: str) -> dict:
    handler = _HANDLERS.get(mode)
    if handler is None:
        raise ValueError(f"Unknown mode: {mode!r}. Must be one of: {', '.join(sorted(VALID_MODES))}.")
    return handler(ctx)
