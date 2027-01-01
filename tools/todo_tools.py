"""
To-Do List and Daily Task Management System for Yum.
Supports adding, listing, completing, and clearing persistent tasks across sessions.
"""

import json
import threading
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Any

from config import TODOS_FILE_PATH

_todos_lock = threading.RLock()


def _load_todos() -> List[Dict[str, Any]]:
    """Load todos from JSON file with lock."""
    with _todos_lock:
        if not TODOS_FILE_PATH.exists():
            return []
        try:
            with TODOS_FILE_PATH.open("r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception as e:
            print(f"[TODO] Error loading {TODOS_FILE_PATH}: {e}")
            return []


def get_all_todos_data() -> List[Dict[str, Any]]:
    """Return all to-do items as structured dictionaries for UI display."""
    return _load_todos()


def _save_todos(todos: List[Dict[str, Any]]) -> bool:
    """Save todos to JSON file with lock."""
    with _todos_lock:
        try:
            TODOS_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
            with TODOS_FILE_PATH.open("w", encoding="utf-8") as f:
                json.dump(todos, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print(f"[TODO] Error saving {TODOS_FILE_PATH}: {e}")
            return False


def _emit_todo_hud(title: str, content: str, meta: Optional[dict] = None) -> None:
    """Emit a notification card to the Dynamic Island HUD if connected."""
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        if bridge:
            bridge.emit_card(
                title=title,
                content=content,
                card_type="todo",
                meta=meta or {},
            )
    except Exception:
        pass


def _normalize_due_date(due: Optional[str]) -> str:
    """Normalize user input due dates into standard strings."""
    if not due:
        return "today"
    d = due.lower().strip()
    if d in ("today", "tonight"):
        return "today"
    if d in ("tomorrow", "tmr"):
        return "tomorrow"
    if "next week" in d:
        return "next week"
    return due.strip()


def add_todo(task: str, due_date: str = "today", priority: str = "normal") -> str:
    """
    Add a task to the user's persistent to-do list.
    
    Args:
        task: The task description (e.g. 'review machine learning code', 'buy groceries').
        due_date: When the task is due ('today', 'tomorrow', or specific day/date).
        priority: Priority level ('low', 'normal', 'high').
    """
    clean_task = task.strip().strip("\"'").capitalize()
    if not clean_task:
        return "Please specify a task to add."

    normalized_due = _normalize_due_date(due_date)
    clean_priority = priority.lower().strip() if priority else "normal"
    if clean_priority not in ("low", "normal", "high"):
        clean_priority = "normal"

    with _todos_lock:
        todos = _load_todos()
        next_id = max([t.get("id", 0) for t in todos], default=0) + 1

        new_item = {
            "id": next_id,
            "task": clean_task,
            "due_date": normalized_due,
            "priority": clean_priority,
            "completed": False,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "completed_at": None,
        }
        todos.append(new_item)
        _save_todos(todos)

    _emit_todo_hud(
        title="Task Added",
        content=f"#{next_id}: {clean_task} (Due: {normalized_due})",
        meta={"task_id": next_id, "task": clean_task, "due_date": normalized_due},
    )

    due_phrase = f" for {normalized_due}" if normalized_due else ""
    return f"Got it. Added task #{next_id}: '{clean_task}'{due_phrase}."


def list_todos(filter_status: str = "pending") -> str:
    """
    List tasks from the to-do list.
    
    Args:
        filter_status: Filter tasks by 'pending', 'completed', 'all', 'today', or 'tomorrow'.
    """
    status_lower = filter_status.lower().strip() if filter_status else "pending"
    todos = _load_todos()

    if not todos:
        return "Your to-do list is currently empty."

    filtered = []
    for t in todos:
        is_done = t.get("completed", False)
        due = t.get("due_date", "today").lower()

        if status_lower in ("pending", "active", "todo", "open") and not is_done:
            filtered.append(t)
        elif status_lower in ("completed", "done") and is_done:
            filtered.append(t)
        elif status_lower == "today" and not is_done and due in ("today", "tonight"):
            filtered.append(t)
        elif status_lower in ("tomorrow", "tmr") and not is_done and due in ("tomorrow", "tmr"):
            filtered.append(t)
        elif status_lower in ("all", "*"):
            filtered.append(t)

    if not filtered:
        if status_lower in ("pending", "active"):
            return "You have no pending tasks on your to-do list."
        elif status_lower == "today":
            return "You don't have any tasks scheduled for today."
        elif status_lower in ("tomorrow", "tmr"):
            return "You don't have any tasks scheduled for tomorrow."
        return f"No tasks found matching filter: {filter_status}."

    lines = []
    for item in filtered:
        idx = item.get("id")
        task_text = item.get("task")
        due = item.get("due_date", "today")
        priority = item.get("priority", "normal")
        is_done = item.get("completed", False)
        
        due_tag = f", due {due}" if due and not is_done else ""
        prio_tag = " (high priority)" if priority == "high" and not is_done else ""
        prefix = f"[Done] Task #{idx}" if is_done else f"Task #{idx}"
        lines.append(f"{prefix}: {task_text}{due_tag}{prio_tag}")

    summary_text = "\n".join(lines)
    _emit_todo_hud(
        title=f"To-Do List ({len(filtered)} items)",
        content=summary_text,
        meta={"count": len(filtered)},
    )
    return f"Here are your {status_lower} tasks:\n{summary_text}"


def complete_todo(task_identifier: str) -> str:
    """
    Mark a task on the to-do list as completed.
    
    Args:
        task_identifier: Task number (e.g. '1', '2') or a keyword from the task name.
    """
    ident = str(task_identifier).strip().lower()
    if not ident:
        return "Please specify which task number or name to complete."

    with _todos_lock:
        todos = _load_todos()
        target = None

        # 1. Try matching numeric ID
        if ident.isdigit():
            target_id = int(ident)
            for t in todos:
                if t.get("id") == target_id:
                    target = t
                    break

        # 2. Try matching keyword in task description
        if not target:
            for t in todos:
                if not t.get("completed", False) and ident in t.get("task", "").lower():
                    target = t
                    break

        # 3. Fallback: search even completed if not found
        if not target:
            for t in todos:
                if ident in t.get("task", "").lower():
                    target = t
                    break

        if not target:
            return f"Couldn't find any task matching '{task_identifier}'."

        if target.get("completed", False):
            return f"Task #{target.get('id')} ('{target.get('task')}') was already completed."

        target["completed"] = True
        target["completed_at"] = datetime.now().isoformat(timespec="seconds")
        _save_todos(todos)

    _emit_todo_hud(
        title="Task Completed",
        content=f"Completed #{target.get('id')}: {target.get('task')}",
        meta={"task_id": target.get("id"), "status": "completed"},
    )
    return f"Great job! Marked task #{target.get('id')} ('{target.get('task')}') as completed."


def delete_todo(task_identifier: str) -> str:
    """
    Delete one or more tasks from the to-do list entirely.
    
    Args:
        task_identifier: Task number (e.g. '1'), multiple numbers ('2 and 3', '1, 2'), or keyword.
    """
    raw = str(task_identifier).strip().lower()
    if not raw:
        return "Please specify which task number or name to delete."

    import re
    # Clean words like 'task', 'number', '#'
    cleaned = re.sub(r"\b(?:tasks?|items?|numbers?|#)\b", "", raw).strip()

    if cleaned in ("all", "everything", "*"):
        with _todos_lock:
            todos = _load_todos()
            if not todos:
                return "Your to-do list is already empty."
            removed_count = len(todos)
            _save_todos([])
        _emit_todo_hud(
            title="To-Do List Cleared",
            content=f"Deleted all {removed_count} task(s).",
            meta={"deleted_count": removed_count},
        )
        return f"Deleted all {removed_count} task{'s' if removed_count != 1 else ''} from your to-do list."

    tokens = [t.strip() for t in re.split(r"[,&]|\band\b", cleaned) if t.strip()]
    if not tokens:
        tokens = [raw]

    deleted_names = []
    with _todos_lock:
        todos = _load_todos()

        for ident in tokens:
            target_idx = -1
            if ident.isdigit():
                target_id = int(ident)
                for i, t in enumerate(todos):
                    if t.get("id") == target_id:
                        target_idx = i
                        break
            if target_idx == -1:
                for i, t in enumerate(todos):
                    if ident in t.get("task", "").lower():
                        target_idx = i
                        break

            if target_idx != -1:
                deleted = todos.pop(target_idx)
                deleted_names.append(f"task #{deleted.get('id')} ('{deleted.get('task')}')")

        if deleted_names:
            _save_todos(todos)
            return "Deleted " + " and ".join(deleted_names) + "."
        return f"Couldn't find any task matching '{task_identifier}' to delete."


def clear_completed_todos() -> str:
    """Remove all completed tasks from the to-do list."""
    with _todos_lock:
        todos = _load_todos()
        active = [t for t in todos if not t.get("completed", False)]
        removed_count = len(todos) - len(active)
        if removed_count == 0:
            return "No completed tasks to clear."
        _save_todos(active)
    return f"Cleared {removed_count} completed task{'s' if removed_count != 1 else ''}."


def get_pending_todos_summary() -> str:
    """
    Returns a short natural string summarizing pending tasks for today and upcoming,
    specifically designed for the startup greeting routine.
    """
    todos = _load_todos()
    pending = [t for t in todos if not t.get("completed", False)]
    if not pending:
        return ""

    today_tasks = [t for t in pending if t.get("due_date", "today").lower() in ("today", "tonight")]
    other_tasks = [t for t in pending if t.get("due_date", "today").lower() not in ("today", "tonight")]

    parts = []
    if today_tasks:
        task_names = [f"'{t['task']}'" for t in today_tasks[:3]]
        if len(today_tasks) == 1:
            parts.append(f"1 task for today: {task_names[0]}")
        else:
            joined = ", ".join(task_names[:-1]) + f", and {task_names[-1]}"
            parts.append(f"{len(today_tasks)} tasks for today: {joined}")

    if other_tasks and not today_tasks:
        task_names = [f"'{t['task']}' (due {t.get('due_date')})" for t in other_tasks[:2]]
        parts.append(f"{len(other_tasks)} upcoming task{'s' if len(other_tasks) > 1 else ''}: {', '.join(task_names)}")

    return "; ".join(parts)
