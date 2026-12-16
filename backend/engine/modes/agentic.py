"""
Multi-search modes (agentic, research).

The question is searched first; the model then reads the evidence from every
search and decides whether to search again. The final answer is always written
from the full chunks with the normal grounded prompt, never by the planner.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from itertools import zip_longest

import config
from core.generate import generator
from core.retrieval.scoring import doc_key
from engine.context import RequestContext, build_not_found, build_result

_logger = logging.getLogger(__name__)

EVIDENCE_CHARS = 12_000      # planner view, shared between all searches


@dataclass(frozen=True)
class AgentProfile:
    mode: str
    max_searches: int
    strategy: str


def run_agentic(ctx: RequestContext) -> dict:
    return _run(ctx, AgentProfile(
        mode="agentic",
        max_searches=config.MAX_AGENT_STEPS,
        strategy="Search again only if part of the question is not covered by the evidence.",
    ))


def run_research(ctx: RequestContext) -> dict:
    return _run(ctx, AgentProfile(
        mode="research",
        max_searches=min(config.MAX_AGENT_STEPS + 2, 7),
        strategy=(
            "Be exhaustive: explore every facet of the question with different searches "
            "before choosing \"answer\"."
        ),
    ))


def _run(ctx: RequestContext, profile: AgentProfile) -> dict:
    steps: list[dict] = []
    searches: list[tuple[str, list[dict]]] = []      # (query, chunks new to this search)
    seen: set[tuple] = set()
    done: set[str] = set()

    def search(query: str, thought: str) -> None:
        hits = ctx.retrieve(query, top_k=config.TOP_K_FINAL,
                            stage="searching" if searches else "retrieving")
        new = [h for h in hits if doc_key(h) not in seen]
        seen.update(doc_key(h) for h in new)
        searches.append((query, new))
        done.add(query.strip().lower())
        steps.append({
            "step": len(steps) + 1, "thought": thought, "action": "retrieve",
            "action_input": query,
            "observation": f"Retrieved {len(hits)} chunks, {len(new)} new.",
        })

    search(ctx.search_query, "Search for the question itself.")

    while len(searches) < profile.max_searches:
        plan = _plan(ctx, profile, searches)
        if plan is None:
            break
        thought = str(plan.get("thought") or "")
        query = str(plan.get("action_input") or "").strip()
        if plan.get("action") != "retrieve" or not query or query.lower() in done:
            steps.append({
                "step": len(steps) + 1, "thought": thought, "action": "answer",
                "action_input": "", "observation": "Stopped searching.",
            })
            break
        search(query, thought)

    # Interleave so each search keeps its best chunks if the context is trimmed.
    rounds = zip_longest(*(chunks for _, chunks in searches))
    evidence = [c for r in rounds for c in r if c is not None]
    if not evidence:
        return build_not_found(ctx, profile.mode, steps)
    answer, used = ctx.write_answer(evidence)
    return build_result(ctx, profile.mode, answer, used, steps)


def _plan(ctx: RequestContext, profile: AgentProfile, searches) -> dict | None:
    """Ask the model for the next action. None means: stop and answer."""
    prompt = generator.load_prompt("agent_prompt.txt").format(
        strategy=profile.strategy,
        language=generator.language_name(ctx.language),
        step=len(searches) + 1,
        max_steps=profile.max_searches,
        history=generator.format_history(ctx.history),
        question=ctx.search_query,
        evidence=_render_evidence(searches),
    )
    try:
        with ctx.timed("generation"):
            raw = generator.generate_agent_step(
                "You are a search planner. Respond ONLY with a valid JSON object.",
                prompt, json_mode=True, max_tokens=300)
    except Exception as e:
        _logger.warning("Planning failed, answering with the current evidence: %s", e)
        return None
    plan = _parse_json(raw)
    if plan is None:
        _logger.warning("Planner returned invalid JSON, answering with the current evidence")
    return plan


def _render_evidence(searches, budget: int = EVIDENCE_CHARS) -> str:
    """Show every search, splitting the budget evenly so none is cut off."""
    per_search = budget // len(searches)
    blocks = []
    for i, (query, chunks) in enumerate(searches, 1):
        lines = [f"[Search {i}: {query}]"]
        if not chunks:
            lines.append("(nothing new)")
        for c in chunks:
            meta = c.get("metadata") or {}
            text = c["text"][: per_search // len(chunks)]
            lines.append(f"- ({meta.get('source', '?')}, p. {meta.get('page', '?')}) {text}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _parse_json(text: str) -> dict | None:
    text = re.sub(r"```(?:json)?", "", text or "").strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        value = json.loads(match.group() if match else text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
