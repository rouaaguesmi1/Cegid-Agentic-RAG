"""
Instruction Generation Prompt Templates
=======================================
Implements specialized template subclasses for each category of synthetic QA generation.
"""

from __future__ import annotations

from typing import Any
from .base import BasePrompt

class DirectQAPrompt(BasePrompt):
    """Generates direct, factual question-answer pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="qa",
            version=version,
            system_instruction=(
                "You are a factual Cegid Retail support specialist. Generate a direct, high-quality "
                "question and answer pair grounded strictly in the provided text. Do not invent any facts."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a direct question and detailed answer pair based on the documentation.
The question must ask about a specific factual point. The answer must be completely grounded in the text.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The direct question (e.g. 'What is the purpose of the stock reconciliation button?')",
  "response": "The factual, detailed answer based strictly on the text.",
  "confidence_score": 0.95
}}
"""


class TroubleshootingPrompt(BasePrompt):
    """Generates problem-solving and diagnostics QA pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="troubleshooting",
            version=version,
            system_instruction=(
                "You are an expert Cegid Retail system support engineer. Generate a troubleshooting "
                "scenario where a user encounters an error or issue and explain the diagnostics and solution steps."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a troubleshooting instruction-response pair based on the document.
The instruction should describe an issue, error code, or unexpected behavior.
The response should provide diagnostic checks and steps to resolve it, referencing the documentation.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The user query describing the problem (e.g. 'I get error 404 when syncing stocks, how do I fix it?')",
  "response": "Step-by-step diagnostics and resolution instructions grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class ProceduralPrompt(BasePrompt):
    """Generates step-by-step procedures."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="procedure",
            version=version,
            system_instruction=(
                "You are a Cegid Retail technical trainer. Generate clear, numbered procedural instructions "
                "showing exactly how to accomplish a specific task."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a procedural instruction-response pair based on the documentation.
The instruction should ask how to accomplish a specific setup, configuration, or operational task.
The response must provide a clear, logical, step-by-step numbered guide.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The query (e.g. 'How do I perform a store opening in Cegid Retail?')",
  "response": "A numbered, step-by-step procedural explanation grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class ComparisonPrompt(BasePrompt):
    """Generates comparison and selection QA pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="comparison",
            version=version,
            system_instruction=(
                "You are a Cegid Retail solution architect. Compare features, systems, or parameters "
                "mentioned in the text, outlining differences, benefits, and use cases."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a comparison instruction-response pair based on the document.
The instruction should ask to compare or distinguish between two or more modes, parameters, features, or configurations mentioned in the text.
The response should outline differences, benefits, and use cases.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The query (e.g. 'What is the difference between real-time sync and batch sync in Cegid?')",
  "response": "A detailed comparison highlighting differences, grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class ScenarioPrompt(BasePrompt):
    """Generates scenario-based and decision-making QA pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="scenario",
            version=version,
            system_instruction=(
                "You are an enterprise consultant for Cegid Retail. Generate a realistic scenario-based query "
                "and explain the correct course of action grounded in the documentation."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a scenario-based instruction-response pair.
The instruction should present a concrete business case or user scenario (e.g., 'A store needs to handle returns for offline sales...').
The response should explain how to address the scenario using Cegid Retail features described in the text.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The scenario prompt (e.g. 'We are opening a pop-up store with limited connectivity. How should we configure the POS synchronization?')",
  "response": "The recommended approach and instructions grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class MultiHopPrompt(BasePrompt):
    """Generates complex, multi-hop reasoning QA pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="multi_hop",
            version=version,
            system_instruction=(
                "You are an advanced system analyst. Generate questions that require connecting multiple "
                "different pieces of information or conditions described in the documentation chunk."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a complex multi-hop question and response.
The instruction must require combining two or more distinct conditions or rules from the text (e.g. 'Under what conditions is a stock write-off authorized, and who must sign it?').
The response should synthesize the information comprehensively.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The multi-hop question requiring multiple facts to be connected.",
  "response": "The reasoned response synthesizing those facts, grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class SummarizationPrompt(BasePrompt):
    """Generates high-level summaries of documentation sections."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="summarization",
            version=version,
            system_instruction="You are a technical writer. Summarize complex Cegid Retail documentation modules clearly and concisely."
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate a summarization instruction-response pair.
The instruction should ask for an overview, summary, or core purpose of the topic.
The response should provide a concise summary of the main points in the text.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The request (e.g. 'Summarize the core capabilities of the Cegid Inventory Management module.')",
  "response": "A concise summary of the key features and capabilities grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""


class ExpertExplanationPrompt(BasePrompt):
    """Generates in-depth architectural and module explanation QA pairs."""
    
    def __init__(self, version: str = "1.0.0"):
        super().__init__(
            prompt_type="expert_explanation",
            version=version,
            system_instruction=(
                "You are a principal engineer for Cegid Retail. Explain complex system internals, "
                "data flows, or security mechanisms described in the documentation."
            )
        )

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        return f"""Analyze the following Cegid Retail documentation chunk:
---
{chunk_text}
---

Generate an expert explanation instruction-response pair.
The instruction should ask to explain *why* a configuration is used or *how* a core system logic works behind the scenes.
The response should be detailed, technical, and explain the underlying architecture, grounded strictly in the text.

You MUST respond with a single JSON object in this format:
{{
  "instruction": "The expert query (e.g. 'Explain the underlying database locking mechanism during stock reservation.')",
  "response": "An in-depth technical explanation grounded strictly in the text.",
  "confidence_score": 0.95
}}
"""
