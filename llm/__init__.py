"""
LLM subpackage for Yum: prompts, history management, and Ollama client.
"""

from llm.prompts import SYSTEM_PROMPT, FAST_CHAT_PROMPT, BRAIN_PROMPT
from llm.history import prune_history
from llm.client import chat_with_llm

__all__ = ["SYSTEM_PROMPT", "FAST_CHAT_PROMPT", "BRAIN_PROMPT", "prune_history", "chat_with_llm"]

