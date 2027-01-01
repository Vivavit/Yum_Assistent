"""
Conversation history pruning, truncation, and prompt-sanitization helpers for Yum.
"""

import re
from typing import List, Dict, Any
from config import MAX_HISTORY_MESSAGES, MAX_TOOL_RESULT_CHARS

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PROMPT_INJECTION_TAGS_RE = re.compile(
    r"(?i)\[\s*SYSTEM(?:\s+(?:NOTE|REMINDER|CORRECTION|PROMPT))?\s*:[^\]]*\]"
    r"|</?(?:system|assistant|user|instruction|prompt)>"
)


def truncate_tool_content(content: Any, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Truncate a tool output string to max_chars to avoid context overflow."""
    text = str(content) if content is not None else ""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n... [Content truncated for context efficiency]"


def sanitize_untrusted_text(text: Any, max_len: int = 1000) -> str:
    """Sanitize untrusted external text (window titles, web/tool snippets) before prompt interpolation."""
    if text is None:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", str(text))
    cleaned = _PROMPT_INJECTION_TAGS_RE.sub("", cleaned)
    # Neutralize fake role prefixes at line starts
    cleaned = re.sub(r"(?im)^(\s*)(system|assistant|user)\s*:", r"\1[\2]:", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + "..."
    return cleaned


def prune_history(
    history: List[Dict[str, Any]],
    max_messages: int = MAX_HISTORY_MESSAGES,
    max_tool_chars: int = MAX_TOOL_RESULT_CHARS,
) -> List[Dict[str, Any]]:
    """
    Prune conversation history to maintain context limits and prevent token exhaustion.
    Preserves system prompt at history[0] and retains up to max_messages recent dialogue items.
    Truncates oversized tool outputs in past turns and ensures no orphaned tool responses.
    """
    if len(history) <= 1:
        return history

    system_msg = history[0]
    dialogue: List[Dict[str, Any]] = []

    # Copy messages, truncate oversized tool outputs, and drop orphaned tool responses
    has_preceding_tool_call = False
    for msg in history[1:]:
        role = msg.get("role")
        if role == "tool":
            if not has_preceding_tool_call:
                continue  # Drop orphaned tool message (e.g. from direct command routing)
            copied = dict(msg)
            if isinstance(copied.get("content"), str):
                copied["content"] = truncate_tool_content(copied["content"], max_tool_chars)
            dialogue.append(copied)
        else:
            copied = dict(msg)
            dialogue.append(copied)
            has_preceding_tool_call = (role == "assistant" and bool(copied.get("tool_calls")))

    if len(dialogue) <= max_messages:
        return [system_msg, *dialogue]

    # Slice down to recent max_messages
    sliced = dialogue[-max_messages:]

    # Ensure slice starts cleanly on a 'user' turn to avoid orphaned tool messages
    first_user_idx = None
    for i, msg in enumerate(sliced):
        if msg.get("role") == "user":
            first_user_idx = i
            break

    if first_user_idx is not None:
        sliced = sliced[first_user_idx:]
    else:
        # Fallback: remove any leading tool messages
        while sliced and sliced[0].get("role") == "tool":
            sliced.pop(0)

    return [system_msg, *sliced]
