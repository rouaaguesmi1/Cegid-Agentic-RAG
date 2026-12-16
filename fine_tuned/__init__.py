"""
fine_tuned package init
"""
from .assistant import FineTunedCegidAssistant, AssistantResponse, ConversationTurn

__all__ = ["FineTunedCegidAssistant", "AssistantResponse", "ConversationTurn"]
__version__ = "1.0.0"
