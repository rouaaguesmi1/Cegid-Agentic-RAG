"""
Prompt Adapter for Cegid RAG Model
Connects to your existing prompt_engine
"""

from pathlib import Path
import sys

# Add project root
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from prompt_engine.base import BasePrompt
    from prompt_engine.templates import PromptTemplates
    
    class PromptAdapter:
        def __init__(self):
            self.base = BasePrompt()
            self.templates = PromptTemplates()
        
        def format_qa(self, question: str) -> str:
            """Format QA prompt using your templates."""
            return self.templates.qa_format(
                question=question,
                system_prompt=self.base.get_system_prompt()
            )
        
        def format_rag(self, question: str, context: str) -> str:
            """Format RAG prompt with context."""
            return self.templates.rag_format(
                question=question,
                context=context,
                system_prompt=self.base.get_system_prompt()
            )
    
    PROMPTS_AVAILABLE = True
    
except ImportError as e:
    print(f"Could not load prompt_engine: {e}")
    PROMPTS_AVAILABLE = False
    
    class PromptAdapter:
        def format_qa(self, question: str) -> str:
            return f"<start_of_turn>user\n{question}<end_of_turn>\n<start_of_turn>model\n"
        
        def format_rag(self, question: str, context: str) -> str:
            return f"<start_of_turn>user\nContext: {context}\n\nQuestion: {question}<end_of_turn>\n<start_of_turn>model\n"