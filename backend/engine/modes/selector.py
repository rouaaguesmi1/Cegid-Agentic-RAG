"""Choose the execution mode. All feature-flag and keyword rules live here."""
from __future__ import annotations

import re

import config

EXPLICIT_MODES = frozenset({"classic", "agentic", "fast", "research", "analysis"})

# Questions that usually need more than one search.
_COMPLEX = re.compile(
    r"\b(compare|why|how does|explain in detail|summarize|list all|"
    r"what are the differences|analy[sz]e|give me a report|"
    r"comparer?|pourquoi|comment|explique[rz]?|résume[rz]?|liste[rz]?|différences?)\b",
    re.IGNORECASE,
)
_CEGID = re.compile(r"\b(cegid|retail|y2|w1|cbr|cpos)\b", re.IGNORECASE)


def select_mode(query: str, explicit_mode: str = "auto", output_mode: str = "answer") -> str:
    """
    Resolve the requested mode to one the router can run.

    The fine-tuned Cegid model only answers questions, so it is never used for
    summaries or reports; "cegid" falls back to "classic" there, or when disabled.
    """
    cegid_available = config.FINE_TUNED_CEGID_ENABLED and output_mode == "answer"

    if explicit_mode == "cegid":
        return "cegid" if cegid_available else "classic"
    if explicit_mode in EXPLICIT_MODES:
        return explicit_mode

    if cegid_available and _CEGID.search(query):
        return "cegid"
    if _COMPLEX.search(query) or len(query.split()) > 25:
        return "agentic"
    return "classic"
