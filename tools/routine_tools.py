"""
Proactive Routine & Daily Scheduling Tools for Yum V6.
Provides comprehensive morning briefings, end-of-day standups, and recurring routine management.
"""

from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional, Tuple
import requests

from config import PROJECT_ROOT, YUM_PROJECTS_DIR, YUM_WORKSPACE_ROOT, YUM_YOUTUBE_DIR
from tools.audit import audit_tool_event
from tools.todo_tools import get_pending_todos_summary, list_todos
from tools.journal_tools import read_recent_journal
from tools.git_tools import git_log

_routines_lock = threading.Lock()
_DEFAULT_SKILLS_TEMPLATE = f"""# Yum Skills & Workflows

## Workflows
- Ask what apps, URLs, or projects to open the first time a routine (like coding, YouTube, or Unreal) is requested, then save it with `save_routine`.
- Never change system volume unless explicitly asked.

## Explaining Visually
- Pick the clearest `overlay_explain` visual: `photo` for real-world subjects with callout labels, `flow` for systems, `mindmap` for concepts, `timeline` for sequences, `table` for comparisons, `bars` for metrics, `model3d` for 3D concepts, `card` for summaries, and multi-step `beats` for animated walkthroughs.

## Projects & YouTube
- Keep user projects in `{YUM_PROJECTS_DIR}` and YouTube scripts/ideas in `{YUM_YOUTUBE_DIR}`.

## Preferences
- Edit this file anytime to customize Yum's workflows, tools, and personal habits.
"""


def _workspace_available() -> bool:
    try:
        if YUM_WORKSPACE_ROOT.exists():
            return True
        if YUM_WORKSPACE_ROOT.anchor and Path(YUM_WORKSPACE_ROOT.anchor).exists():
            YUM_WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
            return True
    except OSError:
        pass
    return False


def _routines_file_path() -> Path:
    if _workspace_available():
        return YUM_WORKSPACE_ROOT / "routines.json"
    return PROJECT_ROOT / "data" / "routines.json"


def _skills_file_path() -> Path:
    if _workspace_available():
        return YUM_WORKSPACE_ROOT / "skills.md"
    return PROJECT_ROOT / "data" / "skills.md"


def _load_routines_unlocked() -> Dict[str, Dict[str, Any]]:
    path = _routines_file_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    routines: Dict[str, Dict[str, Any]] = {}
    for key, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        display_name = str(entry.get("name") or key).strip()
        if not display_name:
            continue
        apps_raw = entry.get("apps") or []
        apps = [str(a).strip() for a in apps_raw if str(a).strip()] if isinstance(apps_raw, list) else []
        notes = str(entry.get("notes") or "").strip()
        routines[display_name.lower()] = {
            "name": display_name,
            "apps": apps,
            "notes": notes,
        }
    return routines


def _save_routines_unlocked(routines: Dict[str, Dict[str, Any]]) -> None:
    path = _routines_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{path}.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(routines, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


def get_routine(name: str = "") -> str:
    """Return a saved routine's apps/notes (case-insensitive) or list all saved routines."""
    clean_name = (name or "").strip()
    with _routines_lock:
        routines = _load_routines_unlocked()

    if not clean_name:
        audit_tool_event("get_routine", {"name": ""}, "listed")
        if not routines:
            return (
                "No routines are saved yet. Ask the user what apps, URLs, or projects they want opened "
                "and offer to remember it with save_routine."
            )
        lines = ["Saved routines:"]
        for entry in routines.values():
            apps_str = ", ".join(entry["apps"]) if entry["apps"] else "(none)"
            line = f"- {entry['name']}: {apps_str}"
            if entry["notes"]:
                line += f" (notes: {entry['notes']})"
            lines.append(line)
        return "\n".join(lines)

    entry = routines.get(clean_name.lower())
    if entry is None:
        audit_tool_event("get_routine", {"name": clean_name}, "not_found")
        return (
            f"Routine '{clean_name}' is not saved yet. Ask the user warmly what they want opened "
            f"(apps, URLs, or projects) for '{clean_name}' and offer to save it with save_routine."
        )

    audit_tool_event("get_routine", {"name": clean_name}, "found")
    apps_str = ", ".join(entry["apps"]) if entry["apps"] else "(none)"
    msg = f"Routine '{entry['name']}': open {apps_str}."
    if entry["notes"]:
        msg += f" Notes: {entry['notes']}"
    return msg


def save_routine(name: str, apps: List[str], notes: str = "") -> str:
    """Save or update a named routine with chosen apps/URLs/projects and optional notes."""
    clean_name = (name or "").strip()
    if not clean_name:
        return "Please provide a routine name (for example 'coding', 'youtube', or 'unreal')."

    if isinstance(apps, str):
        raw_apps = apps.splitlines() if "\n" in apps else apps.split(",")
    elif isinstance(apps, (list, tuple)):
        raw_apps = list(apps)
    else:
        raw_apps = []

    clean_apps: List[str] = []
    seen = set()
    for item in raw_apps:
        val = str(item).strip()
        if val and val.lower() not in seen:
            seen.add(val.lower())
            clean_apps.append(val)

    if not clean_apps:
        return f"Routine '{clean_name}' needs at least one app, URL, or project to open."

    clean_notes = (notes or "").strip()
    with _routines_lock:
        routines = _load_routines_unlocked()
        routines[clean_name.lower()] = {
            "name": clean_name,
            "apps": clean_apps,
            "notes": clean_notes,
        }
        _save_routines_unlocked(routines)

    audit_tool_event("save_routine", {"name": clean_name, "apps": clean_apps}, "saved")
    summary = f"Saved routine '{clean_name}' with: {', '.join(clean_apps)}."
    if clean_notes:
        summary += f" Notes: {clean_notes}"
    return summary


def get_routines_snapshot() -> str:
    """Return a compact 1-line summary of saved routines for system context, or '' if none."""
    with _routines_lock:
        routines = _load_routines_unlocked()
    if not routines:
        return ""
    parts = []
    for entry in routines.values():
        apps_str = ", ".join(entry["apps"]) if entry["apps"] else "none"
        parts.append(f"{entry['name']} ({apps_str})")
    return "Saved routines: " + " | ".join(parts)


def ensure_skills_file() -> str:
    """Create skills.md in Yum's workspace with a friendly template if missing and return up to 2500 chars."""
    path = _skills_file_path()
    try:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_DEFAULT_SKILLS_TEMPLATE, encoding="utf-8")
        return path.read_text(encoding="utf-8").strip()[:2500]
    except OSError:
        return ""


_SKILL_LINE_RE = re.compile(r"^\s*-\s*\*\*(.+?)\*\*\s*:\s*(.*)$")


def _find_learned_skills_bounds(lines: List[str]) -> Optional[Tuple[int, int]]:
    header_idx: Optional[int] = None
    for idx, line in enumerate(lines):
        if line.strip().lower() == "## learned skills":
            header_idx = idx
            break
    if header_idx is None:
        return None
    end_idx = len(lines)
    for idx in range(header_idx + 1, len(lines)):
        if lines[idx].lstrip().startswith("## "):
            end_idx = idx
            break
    return header_idx, end_idx


def _write_skills_lines(path: Path, lines: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines).rstrip() + "\n"
    path.write_text(text, encoding="utf-8")


def save_skill(name: str, instructions: str) -> str:
    """Add or update `- **<name>**: <instructions>` under `## Learned Skills` in skills.md."""
    clean_name = (name or "").strip()
    clean_instr = " ".join((instructions or "").split()).strip()
    if not clean_name:
        return "Please provide a skill name."
    if not clean_instr:
        return f"Please provide instructions for skill '{clean_name}'."

    entry_line = f"- **{clean_name}**: {clean_instr}"
    with _routines_lock:
        ensure_skills_file()
        path = _skills_file_path()
        try:
            lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        except OSError as exc:
            return f"Could not read skills file: {exc}"

        bounds = _find_learned_skills_bounds(lines)
        updated = False
        if bounds is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.extend(["## Learned Skills", entry_line])
        else:
            header_idx, end_idx = bounds
            for idx in range(header_idx + 1, end_idx):
                match = _SKILL_LINE_RE.match(lines[idx])
                if match and match.group(1).strip().lower() == clean_name.lower():
                    lines[idx] = entry_line
                    updated = True
                    break
            if not updated:
                insert_idx = end_idx
                while insert_idx > header_idx + 1 and not lines[insert_idx - 1].strip():
                    insert_idx -= 1
                lines.insert(insert_idx, entry_line)

        try:
            _write_skills_lines(path, lines)
        except OSError as exc:
            return f"Could not write skills file: {exc}"

    action = "updated" if updated else "saved"
    audit_tool_event("save_skill", {"name": clean_name}, action)
    return f"{'Updated' if updated else 'Saved'} skill '{clean_name}'."


def list_skills() -> str:
    """List all saved skills under `## Learned Skills` in skills.md."""
    with _routines_lock:
        path = _skills_file_path()
        if not path.is_file():
            audit_tool_event("list_skills", {}, "empty")
            return "No learned skills saved yet."
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            return f"Could not read skills file: {exc}"

    bounds = _find_learned_skills_bounds(lines)
    if bounds is None:
        audit_tool_event("list_skills", {}, "empty")
        return "No learned skills saved yet."

    header_idx, end_idx = bounds
    skills: List[str] = []
    for line in lines[header_idx + 1 : end_idx]:
        match = _SKILL_LINE_RE.match(line)
        if match:
            skills.append(f"- {match.group(1).strip()}: {match.group(2).strip()}")

    audit_tool_event("list_skills", {"count": len(skills)}, "listed")
    if not skills:
        return "No learned skills saved yet."
    return "Learned skills:\n" + "\n".join(skills)


def forget_skill(name: str) -> str:
    """Remove a saved skill by name (case-insensitive) from `## Learned Skills` in skills.md."""
    clean_name = (name or "").strip()
    if not clean_name:
        return "Please provide the skill name to forget."

    with _routines_lock:
        path = _skills_file_path()
        if not path.is_file():
            return f"Skill '{clean_name}' was not found."
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            return f"Could not read skills file: {exc}"

        bounds = _find_learned_skills_bounds(lines)
        if bounds is None:
            return f"Skill '{clean_name}' was not found."

        header_idx, end_idx = bounds
        new_section: List[str] = []
        removed = False
        for line in lines[header_idx + 1 : end_idx]:
            match = _SKILL_LINE_RE.match(line)
            if match and match.group(1).strip().lower() == clean_name.lower():
                removed = True
                continue
            new_section.append(line)

        if not removed:
            audit_tool_event("forget_skill", {"name": clean_name}, "not_found")
            return f"Skill '{clean_name}' was not found."

        new_lines = lines[: header_idx + 1] + new_section + lines[end_idx:]
        try:
            _write_skills_lines(path, new_lines)
        except OSError as exc:
            return f"Could not write skills file: {exc}"

    audit_tool_event("forget_skill", {"name": clean_name}, "removed")
    return f"Forgot skill '{clean_name}'."


def get_daily_briefing() -> str:
    """
    Generate an intelligent morning briefing:
    - Current time and greeting
    - Weather conditions and temperature
    - Pending to-do tasks and urgent deadlines
    - Recent journal focus or mood
    """
    audit_tool_event("get_daily_briefing", {}, "executed")
    now = datetime.now()
    hour = now.hour
    time_greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"

    briefing_parts = [
        f"{time_greeting}! Here is your daily briefing for {now.strftime('%A, %B %d')}:"
    ]

    # 1. Weather
    try:
        w_resp = requests.get("https://wttr.in/?format=j1", timeout=3)
        if w_resp.status_code == 200:
            w_data = w_resp.json()
            cond = w_data["current_condition"][0]
            temp_c = cond["temp_C"]
            desc = cond["weatherDesc"][0]["value"]
            briefing_parts.append(f"- Weather: {desc}, {temp_c}°C.")
    except Exception:
        pass

    # 2. Todos
    todo_summary = get_pending_todos_summary()
    if todo_summary:
        briefing_parts.append(f"- Priorities: You have {todo_summary}.")
    else:
        briefing_parts.append("- Priorities: No urgent pending tasks on your to-do list.")

    # 3. Journal Context
    try:
        recent_j = read_recent_journal(days=1)
        low_j = (recent_j or "").strip().lower()
        empty_prefixes = (
            "no journal entries",
            "you don't have any journal",
            "no entries found",
            "error reading journal",
        )
        if recent_j and not low_j.startswith(empty_prefixes):
            body_lines = [
                l.strip()
                for l in recent_j.splitlines()
                if l.strip()
                and not l.startswith("#")
                and l.strip() != "---"
                and not l.strip().lower().startswith("here are your recent journal entries")
            ]
            if body_lines:
                briefing_parts.append(f"- Recent Reflection: {body_lines[0][:90]}")
    except Exception:
        pass

    briefing_parts.append("\nHave a productive session! What would you like to tackle first?")
    return "\n".join(briefing_parts)


def get_daily_standup_recap() -> str:
    """
    Generate an end-of-day standup recap:
    - What was committed to Git
    - Pending tasks status
    - Summary of activity
    """
    audit_tool_event("get_daily_standup_recap", {}, "executed")
    now = datetime.now()
    parts = [f"### Daily Standup Recap ({now.strftime('%B %d, %Y')})"]

    # Git activity
    try:
        commits = git_log(max_commits=5)
        if commits and "Recent commits" in commits:
            parts.append(f"\n**Code Commits:**\n{commits}")
        else:
            parts.append("\n**Code Commits:** No commits recorded today.")
    except Exception as e:
        parts.append(f"\n**Code Commits:** {e}")

    # Tasks
    todos = list_todos()
    parts.append(f"\n**To-Do List Status:**\n{todos}")

    return "\n".join(parts)
