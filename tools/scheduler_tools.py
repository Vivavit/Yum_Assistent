"""
Background Timer, Reminder, and Scheduling Engine for Yum.
Supports countdown timers, relative/absolute reminders, background alerting, and HUD events.
"""

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Callable

from config import PROJECT_ROOT

TIMERS_FILE = PROJECT_ROOT / "data" / "timers.json"
MAX_SCHEDULER_SECONDS = 30 * 86400  # 30 days maximum timer/reminder horizon

_timers_lock = threading.RLock()
_active_tasks: Dict[str, Dict[str, Any]] = {}
_daemon_thread: Optional[threading.Thread] = None
_daemon_running = False
_trigger_callback: Optional[Callable[[Dict[str, Any]], None]] = None
_last_triggered_reminder: Optional[Dict[str, Any]] = None


def _save_tasks_disk() -> None:
    """Save active and recent scheduled tasks to disk."""
    try:
        TIMERS_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        to_save = {}
        with _timers_lock:
            for k, v in _active_tasks.items():
                if v.get("status") == "active" or (now - v.get("created_at", now) < 86400):
                    to_save[k] = {
                        "id": v.get("id"),
                        "type": v.get("type"),
                        "label": v.get("label"),
                        "duration_seconds": v.get("duration_seconds"),
                        "target_wall": v.get("target_wall"),
                        "created_at": v.get("created_at"),
                        "status": v.get("status"),
                    }
        with TIMERS_FILE.open("w", encoding="utf-8") as f:
            json.dump(to_save, f, indent=2)
    except Exception as e:
        print(f"[Scheduler disk error]: {e}")


def _load_tasks_disk() -> None:
    """Load pending tasks from disk upon daemon start."""
    if not TIMERS_FILE.exists():
        return
    try:
        with TIMERS_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        now_wall = time.time()
        now_mono = time.monotonic()
        with _timers_lock:
            for k, v in data.items():
                if v.get("status") == "active" and v.get("target_wall", 0) > now_wall:
                    remaining_wall = v["target_wall"] - now_wall
                    v["target_mono"] = now_mono + remaining_wall
                    _active_tasks[k] = v
        active_count = len([t for t in _active_tasks.values() if t.get("status") == "active"])
        if active_count > 0:
            print(f"[Scheduler] Restored {active_count} pending task(s) from persistent storage.")
    except Exception as e:
        print(f"[Scheduler load error]: {e}")


def _format_remaining(remaining_sec: float) -> str:
    """Format seconds into human-readable duration."""
    sec = max(0, int(remaining_sec))
    if sec < 60:
        return f"{sec}s"
    mins = sec // 60
    rem_sec = sec % 60
    if mins < 60:
        return f"{mins}m {rem_sec}s" if rem_sec else f"{mins}m"
    hours = mins // 60
    rem_min = mins % 60
    return f"{hours}h {rem_min}m"


def set_timer(seconds: int, label: str = "Timer") -> str:
    """
    Set a countdown timer for a specific number of seconds.
    Example: set_timer(300, "tea") -> 5-minute timer.
    """
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return "Timer duration must be a positive number of seconds."
    seconds = int(seconds)
    if seconds <= 0 or seconds > MAX_SCHEDULER_SECONDS:
        return f"Timer duration must be between 1 second and {MAX_SCHEDULER_SECONDS // 86400} days."

    clean_label = label.strip() if label else "Timer"
    task_id = f"timer_{int(time.time())}_{len(_active_tasks) + 1}"
    target_time = time.monotonic() + seconds
    wall_target = time.time() + seconds

    task = {
        "id": task_id,
        "type": "timer",
        "label": clean_label,
        "duration_seconds": seconds,
        "target_mono": target_time,
        "target_wall": wall_target,
        "created_at": time.time(),
        "status": "active",
    }

    with _timers_lock:
        _active_tasks[task_id] = task
        _save_tasks_disk()

    # Notify HUD if bridge available
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        bridge.emit_card(
            title=f"Timer Set: {_format_remaining(seconds)}",
            content=f"Label: {clean_label}\nEnds in {_format_remaining(seconds)}",
            card_type="timer",
            meta={"task_id": task_id, "seconds": seconds, "label": clean_label},
        )
    except Exception:
        pass

    formatted = _format_remaining(seconds)
    return f"Timer set for {formatted} ({clean_label})."


def set_reminder(target_time_str: str, message: str) -> str:
    """
    Set a reminder for a relative duration (e.g. 'in 20 minutes') or absolute time ('at 4:30 pm').
    Validates hour/minute ranges and maximum duration bounds.
    """
    if not isinstance(target_time_str, str) or not target_time_str.strip():
        return "Could not parse empty reminder time. Try 'in 15 minutes' or 'at 4:30 pm'."

    clean_msg = message.strip() if isinstance(message, str) and message.strip() else "Reminder"
    clean_target = target_time_str.strip().lower()

    seconds: Optional[int] = None

    # Check relative patterns: 'in X minutes', 'in 1 hour', 'in 45 seconds'
    rel_match = re.search(r"(?:in\s+)?(-?\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)", clean_target)
    if rel_match:
        val = int(rel_match.group(1))
        unit = rel_match.group(2)
        if val <= 0:
            return f"Invalid reminder duration '{target_time_str}': duration must be greater than zero."
        if unit.startswith("s"):
            seconds = val
        elif unit.startswith("m"):
            seconds = val * 60
        elif unit.startswith("h"):
            seconds = val * 3600
        elif unit.startswith("d"):
            seconds = val * 86400
        if seconds is not None and seconds > MAX_SCHEDULER_SECONDS:
            return f"Reminder duration '{target_time_str}' exceeds the maximum of {MAX_SCHEDULER_SECONDS // 86400} days."

    # Check absolute time patterns: 'at 16:30', 'at 4:30 pm', '4pm'
    if seconds is None:
        time_match = re.search(r"(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", clean_target)
        if time_match and (time_match.group(2) is not None or time_match.group(3) is not None or "at " in clean_target):
            hr = int(time_match.group(1))
            mn = int(time_match.group(2)) if time_match.group(2) is not None else 0
            meridiem = time_match.group(3)

            if not (0 <= mn <= 59):
                return f"Invalid reminder time '{target_time_str}': minutes must be between 00 and 59."

            if meridiem:
                if not (1 <= hr <= 12):
                    return f"Invalid reminder time '{target_time_str}': hour must be between 1 and 12 when using {meridiem}."
                if meridiem == "pm" and hr < 12:
                    hr += 12
                elif meridiem == "am" and hr == 12:
                    hr = 0
            else:
                if not (0 <= hr <= 23):
                    return f"Invalid reminder time '{target_time_str}': hour must be between 0 and 23."

            now = datetime.now()
            target_dt = now.replace(hour=hr, minute=mn, second=0, microsecond=0)
            if target_dt <= now:
                target_dt += timedelta(days=1)  # next day if already passed

            seconds = max(1, int((target_dt - now).total_seconds()))

    if seconds is None or seconds <= 0 or seconds > MAX_SCHEDULER_SECONDS:
        return f"Could not parse reminder time '{target_time_str}'. Try 'in 15 minutes' or 'at 4:30 pm'."

    task_id = f"remind_{int(time.time())}_{len(_active_tasks) + 1}"
    target_mono = time.monotonic() + seconds
    wall_target = time.time() + seconds

    task = {
        "id": task_id,
        "type": "reminder",
        "label": clean_msg,
        "duration_seconds": seconds,
        "target_mono": target_mono,
        "target_wall": wall_target,
        "created_at": time.time(),
        "status": "active",
    }

    with _timers_lock:
        _active_tasks[task_id] = task
        _save_tasks_disk()

    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        bridge.emit_card(
            title="Reminder Scheduled",
            content=f"\"{clean_msg}\"\nFiring in {_format_remaining(seconds)}",
            card_type="reminder",
            meta={"task_id": task_id, "seconds": seconds, "message": clean_msg},
        )
    except Exception:
        pass

    return f"Reminder set for {clean_msg} in {_format_remaining(seconds)}."


def list_active_timers_and_reminders() -> str:
    """List all currently running timers and pending reminders with time remaining."""
    with _timers_lock:
        now_mono = time.monotonic()
        active = [
            t for t in _active_tasks.values()
            if t["status"] == "active" and t["target_mono"] > now_mono
        ]

    if not active:
        return "You don't have any active timers or reminders."

    lines = ["Active timers and reminders:"]
    for t in sorted(active, key=lambda x: x["target_mono"]):
        rem = t["target_mono"] - now_mono
        kind = "Timer" if t["type"] == "timer" else "Reminder"
        lines.append(f"- {kind}: {t['label']} ({_format_remaining(rem)} left)")
    return "\n".join(lines)


def cancel_timer(query: str = "all") -> str:
    """Cancel an active timer or reminder by label, or cancel all."""
    q = (query or "").strip().lower()
    cancelled_count = 0

    with _timers_lock:
        for t in _active_tasks.values():
            if t["status"] == "active":
                if q in ("all", "everything", "") or q in t["label"].lower() or q in t["type"]:
                    t["status"] = "cancelled"
                    cancelled_count += 1
        if cancelled_count > 0:
            _save_tasks_disk()

    if cancelled_count == 0:
        return "No matching active timers or reminders found to cancel."
    return f"Cancelled {cancelled_count} active timer/reminder{'s' if cancelled_count > 1 else ''}."


def snooze_reminder(minutes: int = 15, query: str = "") -> str:
    """Snooze a matching active reminder/timer or the most recently triggered reminder."""
    global _last_triggered_reminder
    mins = max(1, min(240, int(minutes)))
    q = (query or "").strip().lower()
    msg: Optional[str] = None

    with _timers_lock:
        now_mono = time.monotonic()
        now_wall = time.time()
        active = sorted(
            (
                t for t in _active_tasks.values()
                if t.get("status") == "active" and t.get("target_mono", 0) > now_mono
            ),
            key=lambda x: (0 if x.get("type") == "reminder" else 1, x.get("target_mono", 0)),
        )

        if q:
            matches = [t for t in active if q in str(t.get("label", "")).lower()]
            if matches:
                target = matches[0]
                target["status"] = "cancelled"
                _save_tasks_disk()
                msg = str(target.get("label", "Reminder"))
            elif _last_triggered_reminder and q in str(_last_triggered_reminder.get("label", "")).lower():
                msg = str(_last_triggered_reminder.get("label", "Reminder"))
                _last_triggered_reminder = None
        else:
            recent_triggered = (
                _last_triggered_reminder is not None
                and (now_wall - float(_last_triggered_reminder.get("triggered_at", now_wall))) <= 600
            )
            if recent_triggered or (not active and _last_triggered_reminder is not None):
                msg = str(_last_triggered_reminder.get("label", "Reminder"))
                _last_triggered_reminder = None
            elif active:
                target = active[0]
                target["status"] = "cancelled"
                _save_tasks_disk()
                msg = str(target.get("label", "Reminder"))

    if not msg:
        return "No active or recent reminder found to snooze."

    set_reminder(f"in {mins} minutes", msg)
    return f"Snoozed '{msg}' for {mins} minute(s)."


def start_scheduler_daemon(on_trigger: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
    """Start background daemon checking timers every second."""
    global _daemon_thread, _daemon_running, _trigger_callback
    _trigger_callback = on_trigger

    if _daemon_running:
        return

    _load_tasks_disk()
    _daemon_running = True

    def _loop():
        while _daemon_running:
            time.sleep(1.0)
            now_mono = time.monotonic()
            expired = []

            with _timers_lock:
                for task in list(_active_tasks.values()):
                    if task["status"] == "active" and now_mono >= task["target_mono"]:
                        task["status"] = "completed"
                        expired.append(task)
                if expired:
                    _save_tasks_disk()

            for task in expired:
                try:
                    _handle_task_expired(task)
                except Exception as err:
                    print(f"[Scheduler error]: {err}")

    _daemon_thread = threading.Thread(target=_loop, daemon=True, name="YumSchedulerDaemon")
    _daemon_thread.start()
    print("Yum scheduler daemon started (1-sec precision).")


def _handle_task_expired(task: Dict[str, Any]):
    """Trigger voice and HUD alert when a timer or reminder expires."""
    global _last_triggered_reminder
    label = task["label"]
    is_timer = (task["type"] == "timer")

    if not is_timer:
        with _timers_lock:
            _last_triggered_reminder = {
                "id": task.get("id"),
                "label": label,
                "triggered_at": time.time(),
            }

    if is_timer:
        announcement = f"Time's up! Your timer for {label} is done."
        card_title = f"⏰ Timer Finished: {label}"
    else:
        announcement = f"Hey! Reminder: {label}."
        card_title = f"🔔 Reminder: {label}"

    print(f"\n[ALERT] {announcement}")

    # Emit Dynamic Island Alert Card
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        bridge.emit_card(
            title=card_title,
            content=announcement,
            card_type="alert",
            meta={"task_id": task["id"], "type": task["type"]},
        )
    except Exception:
        pass

    # Custom trigger callback or speak directly
    if _trigger_callback:
        try:
            _trigger_callback(task)
            return
        except Exception:
            pass

    # Default spoken alert
    try:
        from audio.tts import speak
        speak(announcement)
    except Exception as err:
        print(f"[Scheduler speak error]: {err}")
