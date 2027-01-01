"""
Focus Mode & Distraction Guardrail Tools for Yum.
Tracks active focus sessions, nudges gently on distracting windows, and logs sessions.
"""

from datetime import datetime
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from config import PROJECT_ROOT, YUM_WORKSPACE_ROOT

DISTRACTION_KEYWORDS = (
    "youtube",
    "reddit",
    "tiktok",
    "instagram",
    "facebook",
    "twitter",
    "x.com",
    "netflix",
    "twitch",
    "steam",
    "discord",
)
POLL_INTERVAL_SECONDS = 3.0
NUDGE_DELAY_SECONDS = 15.0
ESCALATE_DELAY_SECONDS = 45.0
NUDGE_COOLDOWN_SECONDS = 60.0
_SW_MINIMIZE = 6

_focus_lock = threading.Lock()
_active_session: Optional[Dict[str, Any]] = None


def _focus_log_path() -> Path:
    try:
        if YUM_WORKSPACE_ROOT.exists():
            return YUM_WORKSPACE_ROOT / "focus_log.json"
        if YUM_WORKSPACE_ROOT.anchor and Path(YUM_WORKSPACE_ROOT.anchor).exists():
            YUM_WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
            return YUM_WORKSPACE_ROOT / "focus_log.json"
    except OSError:
        pass
    return PROJECT_ROOT / "data" / "focus_log.json"


def _append_focus_log(entry: Dict[str, Any]) -> None:
    path = _focus_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        records: List[Dict[str, Any]] = []
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    records = loaded
            except Exception:
                records = []
        records.append(entry)
        path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        print(f"[Focus log error]: {exc}")


def _emit_focus_card(title: str, content: str, meta: Optional[Dict[str, Any]] = None) -> None:
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        if bridge:
            bridge.emit_card(
                title=title,
                content=content,
                card_type="focus",
                meta=meta or {},
            )
    except Exception:
        pass


def _build_log_entry(session: Dict[str, Any], completed: bool) -> Dict[str, Any]:
    elapsed_sec = max(0.0, time.monotonic() - session["start_mono"])
    return {
        "goal": session["goal"],
        "planned_minutes": session["minutes"],
        "elapsed_minutes": round(elapsed_sec / 60.0, 1),
        "completed": completed,
        "nudges": session["nudges"],
        "started_at": session["started_at"],
        "ended_at": datetime.now().isoformat(timespec="seconds"),
    }


def _emit_focus_overlay(text: str, duration_ms: int = 5000) -> None:
    try:
        from server.bridge import get_bridge

        bridge = get_bridge()
        if bridge and getattr(bridge, "running", False):
            bridge.emit_overlay(
                "draw_text",
                {
                    "x": 40,
                    "y": 40,
                    "text": text[:140],
                    "color": "#ffffff",
                    "duration_ms": duration_ms,
                },
            )
    except Exception:
        pass


def _minimize_foreground_window(hwnd: Optional[int] = None) -> bool:
    if sys.platform != "win32":
        xdotool = shutil.which("xdotool")
        if not xdotool:
            return False
        try:
            cmd = [xdotool, "windowminimize", str(hwnd)] if hwnd else [xdotool, "getactivewindow", "windowminimize"]
            res = subprocess.run(cmd, capture_output=True, timeout=3, shell=False)
            return res.returncode == 0
        except Exception:
            return False
    try:
        user32 = ctypes.windll.user32
        target = hwnd or user32.GetForegroundWindow()
        if target:
            return bool(user32.ShowWindow(target, _SW_MINIMIZE))
    except Exception:
        pass
    return False


def _evaluate_focus_tick(
    session: Dict[str, Any],
    title: Optional[str],
    now_mono: float,
    hwnd: Optional[int] = None,
) -> Optional[str]:
    """Evaluate one local window check; returns 'nudge', 'escalate', or None."""
    goal_lower = session["goal"].lower()
    active_keywords = tuple(kw for kw in DISTRACTION_KEYWORDS if kw not in goal_lower)
    if not active_keywords or not title:
        session["distracted_kw"] = None
        session["distracted_since"] = None
        return None

    title_lower = title.lower()
    allowed_until: Dict[str, float] = session.setdefault("allowed_until", {})
    matched_kw = None
    for kw in active_keywords:
        if kw in title_lower:
            if allowed_until.get(kw, 0.0) > now_mono:
                continue
            matched_kw = kw
            break

    if not matched_kw:
        session["distracted_kw"] = None
        session["distracted_since"] = None
        return None

    if session.get("distracted_kw") != matched_kw or session.get("distracted_since") is None:
        session["distracted_kw"] = matched_kw
        session["distracted_since"] = now_mono
        session["escalated_for_streak"] = False
        return None

    streak = now_mono - session["distracted_since"]
    mins_left = max(1, int((session["end_mono"] - now_mono + 59) // 60))

    if streak >= ESCALATE_DELAY_SECONDS and not session.get("escalated_for_streak"):
        session["escalated_for_streak"] = True
        session["last_nudge_mono"] = now_mono
        session["nudges"] += 1
        msg = f"Lock-in alert ({mins_left}m left): back to {session['goal']}!"
        _emit_focus_overlay(msg, duration_ms=6000)
        _emit_focus_card(
            title="Lock-In Guardrail",
            content=f"Still on '{matched_kw}'. Pulling focus back to: {session['goal']} ({mins_left}m left)",
            meta={"goal": session["goal"], "keyword": matched_kw, "minutes_left": mins_left, "strict": session.get("strict", False)},
        )
        if session.get("strict"):
            _minimize_foreground_window(hwnd)
        return "escalate"

    last_nudge = session.get("last_nudge_mono", -NUDGE_COOLDOWN_SECONDS)
    if streak >= NUDGE_DELAY_SECONDS and (now_mono - last_nudge) >= NUDGE_COOLDOWN_SECONDS:
        session["last_nudge_mono"] = now_mono
        session["nudges"] += 1
        msg = f"Lock-in: {mins_left}m left on {session['goal']} (detected {matched_kw})"
        _emit_focus_overlay(msg, duration_ms=4500)
        _emit_focus_card(
            title="Gentle Focus Nudge",
            content=f"Looks like '{matched_kw}' is open. Back to: {session['goal']} ({mins_left}m left)",
            meta={"goal": session["goal"], "keyword": matched_kw, "minutes_left": mins_left},
        )
        return "nudge"

    return None


def _monitor_session(session: Dict[str, Any]) -> None:
    stop_event: threading.Event = session["stop_event"]

    while not stop_event.wait(POLL_INTERVAL_SECONDS):
        now_mono = time.monotonic()
        if now_mono >= session["end_mono"]:
            with _focus_lock:
                global _active_session
                if _active_session is not session:
                    return
                _active_session = None
            _append_focus_log(_build_log_entry(session, completed=True))
            _emit_focus_card(
                title="Focus Session Complete",
                content=f"Finished {session['minutes']}m on: {session['goal']}",
                meta={"goal": session["goal"], "minutes": session["minutes"], "completed": True},
            )
            return

        try:
            from tools.win32_utils import get_foreground_window_info
            info = get_foreground_window_info()
            if isinstance(info, dict):
                hwnd, title = info.get("hwnd"), info.get("title")
            elif isinstance(info, tuple) and len(info) == 2:
                hwnd, title = info
            else:
                hwnd, title = None, None
        except Exception:
            hwnd, title = None, None

        with _focus_lock:
            if _active_session is not session:
                return
            _evaluate_focus_tick(session, title, now_mono, hwnd=hwnd)


def start_focus(goal: str, minutes: int = 25, strict: bool = False) -> str:
    """Start a focus / lock-in session for `goal` lasting `minutes` (clamped to 1..240)."""
    global _active_session
    clean_goal = (goal or "").strip() or "Deep work"
    clamped_minutes = max(1, min(240, int(minutes)))
    strict_mode = bool(strict)

    previous_entry: Optional[Dict[str, Any]] = None
    now_mono = time.monotonic()
    session: Dict[str, Any] = {
        "goal": clean_goal,
        "minutes": clamped_minutes,
        "strict": strict_mode,
        "start_mono": now_mono,
        "end_mono": now_mono + (clamped_minutes * 60),
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "nudges": 0,
        "allowed_until": {},
        "distracted_kw": None,
        "distracted_since": None,
        "last_nudge_mono": -NUDGE_COOLDOWN_SECONDS,
        "escalated_for_streak": False,
        "stop_event": threading.Event(),
    }

    with _focus_lock:
        if _active_session is not None:
            _active_session["stop_event"].set()
            previous_entry = _build_log_entry(_active_session, completed=False)
        _active_session = session

    if previous_entry is not None:
        _append_focus_log(previous_entry)

    thread = threading.Thread(
        target=_monitor_session,
        args=(session,),
        daemon=True,
        name="YumFocusMonitor",
    )
    thread.start()

    mode_label = "strict lock-in" if strict_mode else "focus"
    _emit_focus_card(
        title=f"Focus Started ({clamped_minutes}m)",
        content=f"Goal: {clean_goal} ({mode_label})",
        meta={"goal": clean_goal, "minutes": clamped_minutes, "strict": strict_mode},
    )
    return f"Started {mode_label} session for {clamped_minutes} minute(s): {clean_goal}."


def allow_distraction(site: str, minutes: int = 10) -> str:
    """Temporarily allow a site/app keyword during an active focus session (e.g. for research)."""
    kw = (site or "").strip().lower()
    if not kw:
        return "Tell me which site or app to allow temporarily (for example: youtube)."
    clamped = max(1, min(120, int(minutes or 10)))
    with _focus_lock:
        if _active_session is None:
            return "No focus session active."
        _active_session.setdefault("allowed_until", {})[kw] = time.monotonic() + (clamped * 60)
        if _active_session.get("distracted_kw") == kw:
            _active_session["distracted_kw"] = None
            _active_session["distracted_since"] = None
    return f"Allowed '{kw}' for {clamped} minute(s) during your current focus session."


def stop_focus() -> str:
    """Stop any active focus session, log elapsed minutes, and return a summary."""
    global _active_session
    with _focus_lock:
        if _active_session is None:
            return "No focus session active."
        session = _active_session
        _active_session = None
        session["stop_event"].set()

    entry = _build_log_entry(session, completed=False)
    _append_focus_log(entry)
    _emit_focus_card(
        title="Focus Session Stopped",
        content=f"{entry['goal']} ({entry['elapsed_minutes']}m elapsed)",
        meta=entry,
    )
    return (
        f"Stopped focus session '{entry['goal']}' after "
        f"{entry['elapsed_minutes']} minute(s)."
    )


def get_focus_status() -> str:
    """Return the active focus goal and minutes remaining, or 'No focus session active.'."""
    with _focus_lock:
        if _active_session is None:
            return "No focus session active."
        remaining_sec = max(0.0, _active_session["end_mono"] - time.monotonic())
        mins_left = max(1, int((remaining_sec + 59) // 60)) if remaining_sec > 0 else 0
        goal = _active_session["goal"]
    return f"Focusing on '{goal}' ({mins_left} minute(s) left)."


def get_focus_snapshot() -> str:
    """Return a 1-line focus summary for system context, or '' if inactive."""
    with _focus_lock:
        if _active_session is None:
            return ""
        remaining_sec = max(0.0, _active_session["end_mono"] - time.monotonic())
        mins_left = max(1, int((remaining_sec + 59) // 60)) if remaining_sec > 0 else 0
        goal = _active_session["goal"]
    return f"Active focus: {goal} ({mins_left}m left)"
