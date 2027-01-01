"""
Proactive Screen Context & Active App Awareness for Yum V6.
Detects user workflow context (coding, browsing, terminal, gaming) based on active window title
and process metadata to enable proactive assistance and smart suggestions.
Uses built-in ctypes and psutil (no external win32gui dependency required).
"""

import sys
from typing import Dict, Any

from tools.audit import audit_tool_event
from tools.win32_utils import get_foreground_window_info


def get_screen_work_context() -> Dict[str, Any]:
    """
    Detect the user's current workflow context based on active window title and process.
    Returns:
        category: 'coding', 'browsing', 'terminal', 'gaming', 'creative', or 'general'
        window_title: Title of currently focused window
        process_name: Executable name
        summary: Natural language explanation
    """
    audit_tool_event("get_screen_work_context", {}, "executed")
    try:
        info = get_foreground_window_info()
        if not info:
            is_win = sys.platform == "win32"
            return {
                "category": "general",
                "window_title": "Desktop",
                "process_name": "explorer.exe" if is_win else "desktop",
                "summary": "You are currently on the Windows desktop." if is_win else "You are currently on the Linux desktop.",
            }
        window_title = info["title"] or "Untitled Window"
        proc_name = (info["process"] or "unknown").lower()
    except Exception as e:
        return {
            "category": "general",
            "window_title": "Unknown",
            "process_name": "unknown",
            "summary": f"Could not determine active window ({e}).",
        }

    title_lower = window_title.lower()
    category = "general"

    # Category matching
    if any(app in proc_name for app in ["code", "devenv", "pycharm", "sublime", "notepad++", "studio", "nvim", "vim", "emacs", "cursor", "zed"]):
        category = "coding"
    elif any(app in proc_name for app in ["chrome", "chromium", "brave", "firefox", "msedge", "opera"]):
        category = "browsing"
    elif any(app in proc_name for app in ["cmd", "powershell", "windowsterminal", "conhost", "bash", "zsh", "fish", "gnome-terminal", "konsole", "xfce4-terminal", "alacritty", "kitty", "wezterm", "xterm"]):
        category = "terminal"
    elif any(app in proc_name for app in ["discord", "telegram", "slack", "teams", "whatsapp"]):
        category = "communication"
    elif any(term in title_lower for term in ["steam", "game", "minecraft", "unity", "unreal", "blender"]):
        category = "gaming" if "blender" not in title_lower else "creative"

    # Friendly summary
    if category == "coding":
        summary = f"You are currently writing code in {proc_name} ({window_title})."
    elif category == "browsing":
        summary = f"You are browsing the web on {proc_name} ({window_title})."
    elif category == "terminal":
        summary = f"You are working in the command terminal ({proc_name})."
    elif category == "communication":
        summary = f"You are in a communication app ({proc_name})."
    else:
        summary = f"Your active window is {window_title} ({proc_name})."

    return {
        "category": category,
        "window_title": window_title,
        "process_name": proc_name,
        "summary": summary,
    }


def analyze_active_workflow() -> str:
    """Natural language summary of active workflow for voice or chat response."""
    info = get_screen_work_context()
    return info["summary"]
