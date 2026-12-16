"""
Fast Cegid RAG Model - Optimized for Maximum Speed
===================================================
Fully integrated with prompt_engine for Cegid-specific responses.
"""

from pathlib import Path
import sys
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from typing import Optional, List

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Import your prompt templates
from prompt_engine.base import BasePrompt
from prompt_engine.templates import (
    DirectQAPrompt,
    TroubleshootingPrompt,
    ProceduralPrompt,
    ComparisonPrompt,
    ScenarioPrompt,
    MultiHopPrompt,
    SummarizationPrompt,
    ExpertExplanationPrompt
)


class FastCegidRAGModel:
    """Ultra-fast Cegid-specific model using your prompt templates."""
    
    def __init__(self, model_path: str = None, prompt_type: str = "qa"):
        """
        Initialize the fast model.
        
        Args:
            model_path: Path to merged model (auto-detected)
            prompt_type: Type of prompt to use (qa, troubleshooting, procedure, etc.)
        """
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.prompt_type = prompt_type
        
        # Initialize prompt handler based on type
        self.prompt_handler = self._get_prompt_handler(prompt_type)
        
        # Auto-detect model path
        if model_path is None:
            current_dir = Path(__file__).parent
            possible_paths = [
                current_dir / "merged",
                current_dir / ".." / "merged",
                PROJECT_ROOT / "models" / "1.0.0" / "rag_model" / "merged",
            ]
            
            for path in possible_paths:
                if path.exists():
                    model_path = str(path.absolute())
                    print(f"Found model at: {model_path}")
                    break
            else:
                raise FileNotFoundError("Could not find merged model. Run Phase 10 first.")
        
        print(f"Loading model from: {model_path}")
        
        # Load merged model
        self.model = AutoModelForCausalLM.from_pretrained(
            model_path,
            local_files_only=True,
            torch_dtype=torch.float16,
            device_map="auto",
            trust_remote_code=True,
            low_cpu_mem_usage=True
        )
        
        # Load tokenizer
        self.tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        
        self.model.eval()
        
        # Enable CUDA optimizations
        if self.device == "cuda":
            torch.backends.cudnn.benchmark = True
            torch.cuda.empty_cache()
            allocated = torch.cuda.memory_allocated() / 1024**3
            print(f"GPU Memory: {allocated:.2f} GB")
        
        print(f"✓ Model ready for Cegid {prompt_type.upper()} prompts\n")
        
        # Generation settings (optimized for speed)
        self.fast_settings = {
            "max_new_tokens": 150,
            "do_sample": False,  # Greedy decoding for speed
            "use_cache": True,
            "num_beams": 1,
            "pad_token_id": self.tokenizer.pad_token_id,
            "eos_token_id": self.tokenizer.eos_token_id,
        }
        
        self.balanced_settings = {
            "max_new_tokens": 200,
            "do_sample": True,
            "temperature": 0.5,
            "top_p": 0.9,
            "use_cache": True,
            "num_beams": 1,
            "pad_token_id": self.tokenizer.pad_token_id,
            "eos_token_id": self.tokenizer.eos_token_id,
        }
    
    def _get_prompt_handler(self, prompt_type: str):
        """Get the appropriate prompt handler based on type."""
        handlers = {
            "qa": DirectQAPrompt,
            "troubleshooting": TroubleshootingPrompt,
            "procedure": ProceduralPrompt,
            "comparison": ComparisonPrompt,
            "scenario": ScenarioPrompt,
            "multi_hop": MultiHopPrompt,
            "summarization": SummarizationPrompt,
            "expert": ExpertExplanationPrompt,
        }
        
        handler_class = handlers.get(prompt_type, DirectQAPrompt)
        return handler_class(version="1.0.0")
    
    def generate(self, question: str, context: str = None, mode: str = "fast") -> str:
        """
        Generate answer using your prompt templates.
        
        Args:
            question: User's question
            context: Optional documentation context from RAG
            mode: "fast" or "balanced"
        """
        # Format prompt using your template system
        if context:
            # For RAG with context, use the prompt handler with metadata
            metadata = {"source": "rag", "type": self.prompt_type}
            prompt = self.prompt_handler.render_user(context, metadata)
            # Add the specific question
            prompt = prompt.replace('"instruction": "', f'"instruction": "{question} ')
        else:
            # For direct QA, create a simple prompt
            system = self.prompt_handler.render_system()
            prompt = f"{system}\n\nQuestion: {question}\n\nAnswer based on Cegid Retail documentation:"
        
        # Format for Gemma chat
        full_prompt = f"<start_of_turn>user\n{prompt}<end_of_turn>\n<start_of_turn>model\n"
        
        # Tokenize
        inputs = self.tokenizer(
            full_prompt,
            return_tensors="pt",
            truncation=True,
            max_length=512
        )
        
        # Move to device
        if self.device == "cuda":
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
        
        # Select settings
        settings = self.fast_settings if mode == "fast" else self.balanced_settings
        
        # Generate
        with torch.no_grad():
            outputs = self.model.generate(**inputs, **settings)
        
        # Decode
        response = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        
        # Extract assistant response
        if "<start_of_turn>model" in response:
            response = response.split("<start_of_turn>model")[-1]
        response = response.replace("<end_of_turn>", "").strip()
        
        # Try to parse JSON if it's in that format
        try:
            import json
            if response.startswith("{") and response.endswith("}"):
                data = json.loads(response)
                response = data.get("response", response)
        except:
            pass
        
        return response
    
    def clear_cache(self):
        """Clear GPU cache."""
        if self.device == "cuda":
            torch.cuda.empty_cache()
            print("✓ GPU cache cleared")


# Singleton instance
_model = None

def get_model(prompt_type: str = "qa") -> FastCegidRAGModel:
    """Get or create singleton model instance."""
    global _model
    if _model is None:
        _model = FastCegidRAGModel(prompt_type=prompt_type)
    return _model


if __name__ == "__main__":
    print("Testing Cegid RAG Model with prompt templates...")
    
    # Test different prompt types
    test_cases = [
        ("qa", "How do I reset my password in Cegid Retail?"),
        ("procedure", "What are the steps to generate a sales report?"),
        ("troubleshooting", "My POS sync is failing, how do I fix it?"),
    ]
    
    for prompt_type, question in test_cases:
        print(f"\n{'='*50}")
        print(f"Prompt Type: {prompt_type.upper()}")
        print(f"Question: {question}")
        
        model = FastCegidRAGModel(prompt_type=prompt_type)
        answer = model.generate(question)
        print(f"Answer: {answer[:200]}...")