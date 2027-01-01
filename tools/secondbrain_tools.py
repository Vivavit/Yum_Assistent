"""
Second-Brain Commitments & Follow-Up Tracker for Yum.
Persists open, completed, and dropped commitments across sessions.
"""

from datetime import datetime
import json
from pathlib import Path
import threading
from typing import Any, Dict, List

from config import PROJECT_ROOT, YUM_WORKSPACE_ROOT

_commitments_lock = threading.Lock()
_VALID_STATUSES = ("open", "done", "dropped")


def _commitments_path() -> Path:
    try:
        if YUM_WORKSPACE_ROOT.exists():
            return YUM_WORKSPACE_ROOT / "commitments.json"
        if YUM_WORKSPACE_ROOT.anchor and Path(YUM_WORKSPACE_ROOT.anchor).exists():
            YUM_WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
            return YUM_WORKSPACE_ROOT / "commitments.json"
    except OSError:
        pass
    return PROJECT_ROOT / "data" / "commitments.json"


def _load_unlocked() -> List[Dict[str, Any]]:
    path = _commitments_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception as exc:
        print(f"[SecondBrain load error]: {exc}")
        return []


def _save_unlocked(items: List[Dict[str, Any]]) -> None:
    path = _commitments_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def remember_commitment(text: str, due: str = "") -> str:
    """Save a commitment with an auto-incremented integer ID and return confirmation."""
    clean_text = (text or "").strip()
    if not clean_text:
        return "Please specify the commitment text to remember."
    clean_due = (due or "").strip()

    with _commitments_lock:
        items = _load_unlocked()
        next_id = max((int(c.get("id", 0)) for c in items), default=0) + 1
        entry = {
            "id": next_id,
            "text": clean_text,
            "due": clean_due,
            "status": "open",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        items.append(entry)
        _save_unlocked(items)

    due_note = f" (due: {clean_due})" if clean_due else ""
    return f"Saved commitment #{next_id}: {clean_text}{due_note}."


def list_commitments(include_done: bool = False) -> str:
    """List open commitments (or all commitments if include_done=True) with IDs."""
    with _commitments_lock:
        items = _load_unlocked()

    filtered = items if include_done else [c for c in items if c.get("status", "open") == "open"]
    if not filtered:
        return "No commitments found." if include_done else "No open commitments."

    lines = ["Commitments:" if include_done else "Open commitments:"]
    for c in filtered:
        cid = c.get("id")
        text = c.get("text", "")
        due = c.get("due", "")
        status = c.get("status", "open")
        due_part = f" (due: {due})" if due else ""
        status_part = f" [{status}]" if include_done else ""
        lines.append(f"- #{cid}: {text}{due_part}{status_part}")
    return "\n".join(lines)


def update_commitment(commitment_id: int, status: str = "done") -> str:
    """Update a commitment's status to 'open', 'done', or 'dropped' by integer ID."""
    clean_status = (status or "").strip().lower()
    if clean_status not in _VALID_STATUSES:
        return f"Invalid status '{status}'. Use 'open', 'done', or 'dropped'."

    try:
        target_id = int(commitment_id)
    except (TypeError, ValueError):
        return f"Invalid commitment ID '{commitment_id}'."

    with _commitments_lock:
        items = _load_unlocked()
        for c in items:
            if int(c.get("id", -1)) == target_id:
                c["status"] = clean_status
                _save_unlocked(items)
                return f"Commitment #{target_id} marked as {clean_status}: {c.get('text', '')}."

    return f"Commitment #{target_id} not found."


def get_commitments_snapshot() -> str:
    """Return a compact 1-line summary of open commitments for system context, or '' if none."""
    with _commitments_lock:
        items = _load_unlocked()

    open_items = [c for c in items if c.get("status", "open") == "open"]
    if not open_items:
        return ""

    parts = []
    for c in open_items[:8]:
        due = f" (due {c['due']})" if c.get("due") else ""
        parts.append(f"#{c.get('id')} {c.get('text', '')}{due}")
    suffix = f" (+{len(open_items) - 8} more)" if len(open_items) > 8 else ""
    return "Open commitments: " + " | ".join(parts) + suffix
