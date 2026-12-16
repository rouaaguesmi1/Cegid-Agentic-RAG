"""
Cegid RAG Model - Fine-tuned Gemma 2 for Retail Domain
=======================================================
"""

from pathlib import Path
from typing import Optional, List
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel


class CegidRAGModel:
    """
    Fine-tuned Gemma 2 model for Cegid Retail RAG system.
    """
    
    def __init__(
        self,
        model_path: str = None,
        base_model: str = "unsloth/gemma-2-2b-it-bnb-4bit",
        device: str = "cuda" if torch.cuda.is_available() else "cpu"
    ):
        self.device = device
        
        # Auto-detect model path
        if model_path is None:
            # Look for model in current directory
            current_dir = Path(__file__).parent
            possible_paths = [
                current_dir / "adapter",
                current_dir / "merged",
                current_dir,
            ]
            
            for path in possible_paths:
                if path.exists():
                    model_path = str(path.absolute())
                    print(f"Found model at: {model_path}")
                    break
            else:
                raise FileNotFoundError(
                    "Could not find model files. Please specify model_path.\n"
                    "Example: CegidRAGModel(model_path='./adapter')"
                )
        
        model_path = Path(model_path).absolute()
        print(f"Loading model from: {model_path}")
        
        # Check if this is an adapter or merged model
        is_adapter = (model_path / "adapter_config.json").exists()
        
        if is_adapter:
            print("Loading as LoRA adapter...")
            # Load base model - ensure it goes to the correct device
            base = AutoModelForCausalLM.from_pretrained(
                base_model,
                torch_dtype=torch.float16 if device == "cuda" else torch.float32,
                device_map=None,  # Don't auto-map, we'll handle manually
                trust_remote_code=True
            )
            
            # Move base model to device
            base = base.to(device)
            
            # Load adapter
            self.model = PeftModel.from_pretrained(
                base, 
                str(model_path),
                is_trainable=False
            )
        else:
            print("Loading as merged model...")
            # Load merged model directly to device
            self.model = AutoModelForCausalLM.from_pretrained(
                str(model_path),
                local_files_only=True,
                torch_dtype=torch.float16 if device == "cuda" else torch.float32,
                device_map=None,
                trust_remote_code=True
            )
            # Move to device
            self.model = self.model.to(device)
        
        # Load tokenizer
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(model_path),
            local_files_only=True
        )
        
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        
        self.model.eval()
        
        if device == "cuda":
            allocated = torch.cuda.memory_allocated() / 1024**3
            print(f"GPU memory used: {allocated:.2f} GB")
        
        print(f"✓ Model loaded successfully on {device.upper()}!\n")
    
    def generate(
        self,
        question: str,
        context: Optional[str] = None,
        max_new_tokens: int = 256,
        temperature: float = 0.7
    ) -> str:
        """Generate an answer using the fine-tuned model."""
        
        # Format prompt for Gemma
        if context:
            prompt = f"<start_of_turn>user\nContext: {context}\n\nQuestion: {question}<end_of_turn>\n<start_of_turn>model\n"
        else:
            prompt = f"<start_of_turn>user\n{question}<end_of_turn>\n<start_of_turn>model\n"
        
        # Tokenize and move to device
        inputs = self.tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=512
        )
        
        # Move inputs to same device as model
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        
        # Generate
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                temperature=temperature,
                do_sample=True,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=self.tokenizer.eos_token_id
            )
        
        # Decode
        response = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        
        # Extract just the assistant's response
        if "<start_of_turn>model" in response:
            response = response.split("<start_of_turn>model")[-1]
        response = response.replace("<end_of_turn>", "").strip()
        
        return response
    
    def rag_pipeline(self, question: str, documents: List[str]) -> str:
        """Complete RAG pipeline: combine documents and generate answer."""
        context = "\n\n---\n\n".join(documents)
        return self.generate(question, context)


# Quick test
if __name__ == "__main__":
    print("\n" + "="*50)
    print("Testing Cegid RAG Model")
    print("="*50 + "\n")
    
    # Try to load the model - use merged instead of adapter to avoid issues
    try:
        # First try merged (simpler)
        model = CegidRAGModel(model_path="./merged")
    except:
        try:
            # Then try adapter
            model = CegidRAGModel(model_path="./adapter")
        except Exception as e:
            print(f"Error loading model: {e}")
            print("\nPlease ensure you're in the correct directory:")
            print("cd C:\\Users\\rouaa\\OneDrive\\Documents\\rag-system\\fine_tuned\\models\\1.0.0\\rag_model")
            exit(1)
    
    # Test questions
    test_questions = [
        "How do I reset my password?",
        "How to generate a sales report?",
    ]
    
    for q in test_questions:
        print(f"\n📝 Question: {q}")
        try:
            answer = model.generate(q)
            print(f"🤖 Answer: {answer[:200]}...")
        except Exception as e:
            print(f"Error generating answer: {e}")
        print("-" * 50)
    
    print("\n✅ Model is ready for RAG integration!\n")