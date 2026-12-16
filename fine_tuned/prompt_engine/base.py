"""
Base Prompt Engine Interface
============================
Defines the base class and interface for modular prompt templates.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict

log = logging.getLogger(__name__)

class BasePrompt:
    """Base class for all instruction and QA generation prompts."""
    
    def __init__(
        self,
        prompt_type: str,
        version: str = "1.0.0",
        system_instruction: str | None = None
    ):
        self.prompt_type = prompt_type
        self.version = version
        self.system_instruction = system_instruction or (
            "You are an expert technical documentation assistant specializing in Cegid Retail enterprise software.\n"
            "Your task is to generate high-quality instruction-response pairs based strictly on the provided documentation chunk."
        )

    def render_system(self) -> str:
        """Returns the system instruction prompt."""
        return self.system_instruction

    def render_user(self, chunk_text: str, metadata: dict[str, Any]) -> str:
        """Renders the user prompt combining the chunk and metadata. Should be overridden."""
        raise NotImplementedError("Subclasses must implement render_user.")

    def parse_response(self, response_text: str) -> dict[str, Any] | None:
        """Parses and validates the LLM response. Assumes JSON output."""
        try:
            # Strip markdown code blocks if present
            cleaned = response_text.strip()
            if cleaned.startswith("```"):
                lines = cleaned.split("\n")
                if lines[0].startswith("```json") or lines[0].startswith("```"):
                    lines = lines[1:-1]
                cleaned = "\n".join(lines).strip()
            
            data = json.loads(cleaned)
            if not isinstance(data, dict):
                log.warning(f"Parsed response is not a dictionary: {type(data)}")
                return None
                
            # Perform basic validation of the dictionary fields
            required = ["instruction", "response", "confidence_score"]
            for field in required:
                if field not in data:
                    log.warning(f"Missing required field '{field}' in response.")
                    return None
                    
            return data
        except json.JSONDecodeError as e:
            log.warning(f"Failed to decode JSON response: {e}. Raw response: {response_text[:200]}")
            return None
