"""Unified Idea & Quick-Note Inbox for Yum (stored in data/ideas.json)."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any, Dict, List

from config import PROJECT_ROOT

IDEAS_FILE_PATH: Path = PROJECT_ROOT / "data" / "ideas.json"


def _load_ideas() -> List[Dict[str, Any]]:
    if not IDEAS_FILE_PATH.exists():
        return []
    try:
        data = json.loads(IDEAS_FILE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_ideas(items: List[Dict[str, Any]]) -> None:
    IDEAS_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    IDEAS_FILE_PATH.write_text(
        json.dumps(items, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def get_all_ideas_data() -> List[Dict[str, Any]]:
    """Return all saved ideas as a list of dicts (for UI drawer / bridge)."""
    return _load_ideas()


def _flash_saved_chip(topic: str) -> None:
    """Best-effort 3-second monochrome confirmation chip on the overlay."""
    try:
        from server.bridge import get_bridge

        bridge = get_bridge()
        if bridge and getattr(bridge, "running", False):
            bridge.emit_overlay(
                "draw_text",
                {
                    "x": 40,
                    "y": 40,
                    "text": f"Saved idea -> {topic}"[:80],
                    "color": "#ffffff",
                    "duration_ms": 3000,
                },
            )
    except Exception:
        pass


def save_idea(idea: str, topic: str = "") -> str:
    """Save a quick idea/note into Yum's unified inbox and flash a brief confirmation."""
    clean_idea = (idea or "").strip()
    if not clean_idea:
        return "Tell me the idea you want to save."

    active_app = ""
    try:
        from tools.win32_utils import get_active_window_geometry

        title, _ = get_active_window_geometry()
        active_app = (title or "").strip()[:80]
    except Exception:
        pass

    clean_topic = (topic or "").strip() or "General"
    items = _load_ideas()
    next_id = max((int(it.get("id", 0)) for it in items if str(it.get("id", "")).isdigit()), default=0) + 1
    entry = {
        "id": next_id,
        "idea": clean_idea,
        "topic": clean_topic,
        "app": active_app,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    items.append(entry)
    _save_ideas(items)
    _flash_saved_chip(clean_topic)
    return f"Saved idea #{next_id} under '{clean_topic}': {clean_idea}"


def list_ideas(topic: str = "", limit: int = 15) -> str:
    """List saved ideas, optionally filtered by topic."""
    items = _load_ideas()
    if topic and topic.strip():
        needle = topic.strip().lower()
        items = [
            it for it in items
            if needle in str(it.get("topic", "")).lower() or needle in str(it.get("idea", "")).lower()
        ]
    if not items:
        return f"No saved ideas found for '{topic}'." if topic else "Your idea inbox is empty."

    cap = max(1, min(50, int(limit or 15)))
    recent = items[-cap:]
    lines = [
        f"#{it.get('id')} [{it.get('topic', 'General')}] {it.get('idea', '')}"
        for it in reversed(recent)
    ]
    return "Saved ideas:\n" + "\n".join(lines)


def delete_idea(idea_id: str) -> str:
    """Delete a saved idea by numeric ID, or 'all' to clear the inbox."""
    raw = str(idea_id or "").strip().lower()
    if not raw:
        return "Specify an idea ID or 'all'."
    if raw == "all":
        _save_ideas([])
        return "Cleared all saved ideas."
    try:
        target = int(raw.lstrip("#"))
    except ValueError:
        return f"Invalid idea ID: '{idea_id}'."
    items = _load_ideas()
    kept = [it for it in items if int(it.get("id", -1)) != target]
    if len(kept) == len(items):
        return f"Idea #{target} not found."
    _save_ideas(kept)
    return f"Deleted idea #{target}."
