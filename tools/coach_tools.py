"""
Local Goal/Plan Tracking, Mood Tracking, Progress Review, and Media Detection for Yum.
100% local state stored at PROJECT_ROOT / "data" / "plans.json".
"""

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any, Dict, List

from tools.win32_utils import enumerate_visible_windows

try:
    from config import PROJECT_ROOT
except Exception:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent

PLANS_FILE_PATH = PROJECT_ROOT / "data" / "plans.json"
JOURNAL_FILE_PATH = PROJECT_ROOT / "notes" / "journal.md"
VALID_STEP_STATUSES = ("pending", "in_progress", "done")
_MEDIA_KEYWORDS = ("youtube", "spotify", "soundcloud", "twitch", "netflix", "music")
_WINDOW_KEYWORDS = ("spotify", "vlc", "music", "youtube", "netflix", "brave", "chrome")

_plans_lock = threading.Lock()


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _default_state() -> Dict[str, Any]:
    return {
        "mood": "",
        "mood_note": "",
        "mood_updated_at": "",
        "plans": [],
    }


def _read_state_unlocked() -> Dict[str, Any]:
    if not PLANS_FILE_PATH.exists():
        return _default_state()
    try:
        with PLANS_FILE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _default_state()
        state = _default_state()
        state["mood"] = str(data.get("mood") or "")
        state["mood_note"] = str(data.get("mood_note") or "")
        state["mood_updated_at"] = str(data.get("mood_updated_at") or "")
        plans = data.get("plans")
        state["plans"] = plans if isinstance(plans, list) else []
        return state
    except Exception:
        return _default_state()


def _write_state_unlocked(state: Dict[str, Any]) -> None:
    PLANS_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{PLANS_FILE_PATH}.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, PLANS_FILE_PATH)


def _normalize_steps(steps: Any) -> List[str]:
    if isinstance(steps, str):
        raw_parts = steps.splitlines() if "\n" in steps else steps.split(",")
        return [s.strip() for s in raw_parts if s.strip()]
    if isinstance(steps, (list, tuple)):
        return [str(s).strip() for s in steps if str(s).strip()]
    return []


def _plan_counts(plan: Dict[str, Any]) -> tuple:
    steps = plan.get("steps") or []
    total = len(steps)
    done = sum(1 for s in steps if s.get("status") == "done")
    return done, total


def _next_pending_step(plan: Dict[str, Any]) -> str:
    steps = plan.get("steps") or []
    for s in steps:
        if s.get("status") == "in_progress":
            return f"#{s.get('index')} {s.get('text', '')}".strip()
    for s in steps:
        if s.get("status") == "pending":
            return f"#{s.get('index')} {s.get('text', '')}".strip()
    return ""


def set_goal_plan(title: str, steps: list, mood: str = "") -> str:
    """Create or update a goal plan by case-insensitive title match, optionally updating mood."""
    clean_title = (title or "").strip()
    if not clean_title:
        return "Error: Goal title cannot be empty."

    clean_steps = _normalize_steps(steps)
    if not clean_steps:
        return "Error: Please provide at least one step for the goal plan."

    now = _now_iso()
    formatted_steps = [
        {"index": idx, "text": text, "status": "pending", "note": ""}
        for idx, text in enumerate(clean_steps, start=1)
    ]
    clean_mood = (mood or "").strip()

    with _plans_lock:
        state = _read_state_unlocked()
        plans = state["plans"]
        target = next(
            (p for p in plans if str(p.get("title", "")).strip().lower() == clean_title.lower()),
            None,
        )
        if target is not None:
            target["title"] = clean_title
            target["created_at"] = target.get("created_at") or now
            target["updated_at"] = now
            target["steps"] = formatted_steps
            action = "Updated"
        else:
            plans.append(
                {
                    "title": clean_title,
                    "created_at": now,
                    "updated_at": now,
                    "steps": formatted_steps,
                }
            )
            action = "Created"

        if clean_mood:
            if clean_mood != state.get("mood"):
                state["mood_note"] = ""
            state["mood"] = clean_mood
            state["mood_updated_at"] = now

        _write_state_unlocked(state)

    mood_msg = f" Mood set to '{clean_mood}'." if clean_mood else ""
    return f"{action} goal plan '{clean_title}' with {len(formatted_steps)} steps.{mood_msg}"


def update_plan_progress(
    goal_title: str,
    step_index: int,
    status: str = "done",
    note: str = "",
) -> str:
    """Update a step's status and optional note on a plan matched by substring."""
    clean_query = (goal_title or "").strip().lower()
    if not clean_query:
        return "Error: Goal title cannot be empty."

    norm_status = (status or "").strip().lower()
    if norm_status not in VALID_STEP_STATUSES:
        return f"Error: Invalid status '{status}'. Must be one of {VALID_STEP_STATUSES}."

    try:
        target_idx = int(step_index)
    except (TypeError, ValueError):
        return f"Error: Invalid step index '{step_index}'."

    with _plans_lock:
        state = _read_state_unlocked()
        plans = state["plans"]
        matched_plan = next(
            (p for p in plans if str(p.get("title", "")).strip().lower() == clean_query),
            None,
        )
        if matched_plan is None:
            matched_plan = next(
                (p for p in plans if clean_query in str(p.get("title", "")).lower()),
                None,
            )
        if matched_plan is None:
            return f"No goal plan found matching '{goal_title}'."

        steps = matched_plan.get("steps") or []
        matched_step = next((s for s in steps if s.get("index") == target_idx), None)
        if matched_step is None:
            return (
                f"Step {target_idx} not found on '{matched_plan.get('title', goal_title)}' "
                f"(valid steps: 1-{len(steps)})."
            )

        matched_step["status"] = norm_status
        if note is not None and str(note).strip():
            matched_step["note"] = str(note).strip()
        matched_plan["updated_at"] = _now_iso()

        done_count, total_count = _plan_counts(matched_plan)
        plan_title = matched_plan.get("title", goal_title)
        _write_state_unlocked(state)

    return f"Marked step {target_idx} {norm_status} on '{plan_title}' ({done_count}/{total_count} complete)."


def set_mood(mood: str, note: str = "") -> str:
    """Save current mood, optional note, and timestamp to plans.json."""
    clean_mood = (mood or "").strip()
    if not clean_mood:
        return "Error: Mood cannot be empty."
    clean_note = (note or "").strip()

    with _plans_lock:
        state = _read_state_unlocked()
        state["mood"] = clean_mood
        state["mood_note"] = clean_note
        state["mood_updated_at"] = _now_iso()
        _write_state_unlocked(state)

    note_suffix = f" (note: {clean_note})" if clean_note else ""
    return f"Mood set to '{clean_mood}'{note_suffix}."


def _load_todos_safe() -> List[Dict[str, Any]]:
    try:
        from tools import todo_tools

        loader = getattr(todo_tools, "load_todos", None)
        if callable(loader):
            items = loader()
        else:
            fallback = getattr(todo_tools, "get_all_todos_data", None) or getattr(
                todo_tools, "_load_todos", None
            )
            items = fallback() if callable(fallback) else []
        return items if isinstance(items, list) else []
    except Exception:
        return []


def review_my_progress() -> str:
    """Build a compact plain-text digest of plans, mood, todos, and recent journal notes."""
    with _plans_lock:
        state = _read_state_unlocked()

    lines: List[str] = ["=== Progress Review ==="]

    mood = state.get("mood", "")
    if mood:
        mood_line = f"Mood: {mood}"
        if state.get("mood_note"):
            mood_line += f" — {state['mood_note']}"
        if state.get("mood_updated_at"):
            mood_line += f" (at {state['mood_updated_at']})"
        lines.append(mood_line)
    else:
        lines.append("Mood: (not set)")

    plans = state.get("plans", [])
    if plans:
        lines.append("Goal Plans:")
        for p in plans:
            done, total = _plan_counts(p)
            next_step = _next_pending_step(p)
            next_info = f" | next: {next_step}" if next_step else " | all steps done"
            updated = f" | updated: {p.get('updated_at')}" if p.get("updated_at") else ""
            lines.append(f"- {p.get('title', 'Untitled')}: {done}/{total} done{next_info}{updated}")
    else:
        lines.append("Goal Plans: (none)")

    todos = _load_todos_safe()
    if todos:
        pending_todos = [
            t for t in todos
            if not t.get("completed") and not t.get("done") and t.get("status") != "done"
        ]
        done_todos = len(todos) - len(pending_todos)
        lines.append(f"Todos: {done_todos}/{len(todos)} done, {len(pending_todos)} pending")
        for t in pending_todos[:5]:
            title = t.get("task") or t.get("title") or t.get("text") or str(t)
            lines.append(f"  * [ ] {title}")
    else:
        lines.append("Todos: (none or unavailable)")

    if JOURNAL_FILE_PATH.exists():
        try:
            text = JOURNAL_FILE_PATH.read_text(encoding="utf-8").strip()
            if text:
                snippet = text[-600:]
                if len(text) > 600:
                    snippet = "..." + snippet
                lines.append("Recent Journal:")
                lines.append(snippet)
        except Exception:
            pass

    return "\n".join(lines)


def _get_browser_media_tabs() -> List[str]:
    matches: List[str] = []
    try:
        from tools import browser_tools

        raw = browser_tools.list_tabs()
        if isinstance(raw, str):
            for line in raw.splitlines():
                low = line.lower()
                if any(k in low for k in _MEDIA_KEYWORDS):
                    matches.append(line.strip())
        elif isinstance(raw, list):
            for item in raw:
                text = (
                    f"{item.get('title', '')} {item.get('url', '')}".strip()
                    if isinstance(item, dict)
                    else str(item).strip()
                )
                if text and any(k in text.lower() for k in _MEDIA_KEYWORDS):
                    matches.append(text)
    except Exception:
        pass
    return matches


def _get_windows_media_titles() -> List[str]:
    windows = enumerate_visible_windows(include_process=False)
    found = [
        win["title"]
        for win in windows
        if any(k in win["title"].lower() for k in _WINDOW_KEYWORDS)
    ]
    if sys.platform != "win32":
        playerctl = shutil.which("playerctl")
        if playerctl:
            try:
                res = subprocess.run(
                    [playerctl, "metadata", "--format", "{{playerName}}: {{artist}} - {{title}}"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    shell=False,
                )
                if res.returncode == 0:
                    for line in res.stdout.splitlines():
                        clean = line.strip(" -:")
                        if clean:
                            found.append(clean)
            except Exception:
                pass
    return list(dict.fromkeys(found))


def get_now_playing() -> str:
    """Detect likely playing media from browser tabs and visible Windows media windows."""
    browser_hits = _get_browser_media_tabs()
    window_hits = _get_windows_media_titles()

    if not browser_hits and not window_hits:
        return "No active media tabs or media player windows detected."

    parts: List[str] = ["Now Playing / Media Detected:"]
    if browser_hits:
        parts.append("Browser tabs:")
        for hit in browser_hits[:6]:
            parts.append(f"- {hit}")
    if window_hits:
        parts.append("Open media windows:")
        for title in window_hits[:6]:
            parts.append(f"- {title}")
    return "\n".join(parts)


def get_coach_context_snapshot() -> str:
    """Return a lightweight (<= 450 chars) snapshot of mood and top 2 active plans."""
    with _plans_lock:
        state = _read_state_unlocked()

    mood = state.get("mood", "").strip()
    plans = state.get("plans", [])
    if not mood and not plans:
        return ""

    active = [p for p in plans if _plan_counts(p)[0] < _plan_counts(p)[1]]
    selected = (active or plans)[:2]

    segments: List[str] = []
    if mood:
        note = state.get("mood_note", "").strip()
        segments.append(f"Mood: {mood}" + (f" ({note})" if note else ""))

    for p in selected:
        done, total = _plan_counts(p)
        nxt = _next_pending_step(p)
        next_part = f", next: {nxt}" if nxt else ", complete"
        segments.append(f"Plan '{p.get('title', 'Untitled')}' ({done}/{total}{next_part})")

    summary = " | ".join(segments)
    if len(summary) > 450:
        return summary[:447].rstrip() + "..."
    return summary
