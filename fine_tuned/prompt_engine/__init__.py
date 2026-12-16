"""
Prompt Engine Module
====================
Exposes all prompt templates and factory methods for generating QA pairs.
"""

from __future__ import annotations

from .base import BasePrompt
from .templates import (
    DirectQAPrompt,
    TroubleshootingPrompt,
    ProceduralPrompt,
    ComparisonPrompt,
    ScenarioPrompt,
    MultiHopPrompt,
    SummarizationPrompt,
    ExpertExplanationPrompt,
)

PROMPT_MAP = {
    "qa": DirectQAPrompt,
    "direct_qa": DirectQAPrompt,
    "troubleshooting": TroubleshootingPrompt,
    "procedure": ProceduralPrompt,
    "procedural": ProceduralPrompt,
    "comparison": ComparisonPrompt,
    "scenario": ScenarioPrompt,
    "scenario_based": ScenarioPrompt,
    "multi_hop": MultiHopPrompt,
    "summarization": SummarizationPrompt,
    "expert_explanation": ExpertExplanationPrompt,
}

def get_prompt_engine(prompt_type: str, version: str = "1.0.0") -> BasePrompt:
    """Factory function to get the appropriate prompt engine by type."""
    cls = PROMPT_MAP.get(prompt_type)
    if cls is None:
        raise ValueError(f"Unknown prompt type: {prompt_type}")
    return cls(version=version)

__all__ = [
    "BasePrompt",
    "DirectQAPrompt",
    "TroubleshootingPrompt",
    "ProceduralPrompt",
    "ComparisonPrompt",
    "ScenarioPrompt",
    "MultiHopPrompt",
    "SummarizationPrompt",
    "ExpertExplanationPrompt",
    "get_prompt_engine",
    "PROMPT_MAP",
]
