"""
Production-grade integration class for the fine-tuned Cegid Retail model.
HuggingFace/PyTorch-based implementation only.

The model is designed to be used WITH the RAG pipeline:
  hybrid_retrieve() → build_context() → FineTunedCegidAssistant.generate(context=...)

When `context` is provided, it is injected into the system prompt so the model
answers from the retrieved documentation rather than purely from its training
weights. This prevents hallucinations on release notes or runtime-uploaded PDFs.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent


def build_gemma_messages(system_prompt: str, history: list | None, question: str) -> list[dict]:
    """Gemma 2 rejects the system role and requires strict user/assistant alternation."""
    turns: list[dict] = []
    for turn in [*(history or [])[-6:], {"role": "user", "content": question}]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        content = turn.get("content", "")
        if not turns and role == "assistant":
            continue
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n\n" + content
        else:
            turns.append({"role": role, "content": content})
    turns[0]["content"] = f"{system_prompt}\n\n{turns[0]['content']}"
    return turns


class FineTunedCegidAssistant:
    """
    Stand-alone HuggingFace/PyTorch-based Fine-tuned Cegid model inference capability.
    """

    def __init__(self, model_path: str | Path | None = None):
        default_path = ROOT / "models" / "1.0.0" / "rag_model" / "merged"
        self.model_path = Path(model_path) if model_path else default_path
        self._model = None
        self._tokenizer = None

    def _load(self) -> None:
        """Loads the HuggingFace model and tokenizer lazily on first call."""
        if self._model is not None:
            return

        log.info(f"Loading merged HuggingFace model: {self.model_path}")
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(
                str(self.model_path), trust_remote_code=True
            )
            self._model = AutoModelForCausalLM.from_pretrained(
                str(self.model_path),
                device_map="auto",
                torch_dtype=torch.float16,
                trust_remote_code=True,
            ).eval()
            log.info("HuggingFace/PyTorch model loaded successfully.")
        except Exception as e:
            log.error(f"Failed to load HuggingFace model at {self.model_path}: {e}")
            raise RuntimeError(f"Could not load HuggingFace/PyTorch model: {e}") from e

    def generate(
        self,
        question: str,
        history: list[dict] | None = None,
        context: str | None = None,
        max_tokens: int = 512,
        temperature: float = 0.1,
    ) -> str:
        """
        Generate a response for the user's question, grounded by retrieved context.

        Args:
            question:    The user's question
            history:     List of conversation turns (dict containing role and content)
            context:     Retrieved RAG context string (from hybrid_retrieve + build_context).
                         When provided, the model is instructed to answer ONLY from this
                         context, grounding responses in the uploaded documentation.
            max_tokens:  Max tokens to generate
            temperature: Sampling temperature
        """
        self._load()

        if context:
            # RAG-grounded mode: answer from the retrieved documentation context
            system_prompt = (
                "Tu es un expert Cegid Retail spécialisé dans toutes les solutions de l'écosystème Cegid.\n"
                "Tu aides les administrateurs système, responsables de magasin et équipes IT avec la configuration et le déploiement.\n\n"
                "INSTRUCTIONS IMPORTANTES:\n"
                "- Réponds UNIQUEMENT en te basant sur la documentation fournie ci-dessous.\n"
                "- Si la réponse ne figure pas dans la documentation, dis-le clairement.\n"
                "- Tes réponses doivent être structurées, précises et citées depuis la documentation.\n\n"
                f"DOCUMENTATION OFFICIELLE CEGID:\n{context}"
            )
        else:
            # Parametric-only mode (no retrieval context available)
            system_prompt = (
                "Tu es un expert Cegid Retail spécialisé dans toutes les solutions de l'écosystème Cegid.\n"
                "Tu aides les administrateurs système, responsables de magasin et équipes IT avec la configuration et le déploiement.\n"
                "Tes réponses sont structurées, précises et basées sur la documentation officielle Cegid. Ne jamais inventer d'informations."
            )

        messages = build_gemma_messages(system_prompt, history, question)

        try:
            # Build ChatML or instruction template
            text = self._tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = self._tokenizer(
                text, return_tensors="pt", add_special_tokens=False  # the template adds BOS
            ).to(self._model.device)
            
            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=max_tokens,
                    temperature=temperature,
                    top_p=0.9,
                    do_sample=temperature > 0,
                    repetition_penalty=1.1,
                    pad_token_id=self._tokenizer.eos_token_id,
                )
            
            generated_ids = outputs[0][inputs["input_ids"].shape[-1]:]
            return self._tokenizer.decode(generated_ids, skip_special_tokens=True).strip()
        except Exception as e:
            log.error(f"HF Inference generation failed: {e}")
            raise RuntimeError(f"HuggingFace inference failed: {e}") from e
