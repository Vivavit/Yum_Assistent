"""
Cross-platform window inspection and screen bounds utilities for Yum.
Uses Win32 APIs on Windows and mss / xdotool / wmctrl on Linux.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

import psutil

if sys.platform == "win32":
    from ctypes import wintypes
else:
    wintypes = None  # type: ignore[assignment]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def _get_process_name(pid: int, fallback: str = "unknown") -> str:
    if not pid:
        return fallback
    try:
        return psutil.Process(pid).name()
    except (psutil.Error, OSError, ValueError):
        return fallback


def get_screen_bounds() -> Tuple[int, int]:
    """Return primary display (width, height) on Windows and Linux."""
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            w = int(user32.GetSystemMetrics(0))
            h = int(user32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return w, h
        except Exception:
            pass

    try:
        from mss import mss

        with mss() as screen:
            monitor = screen.monitors[1] if len(screen.monitors) > 1 else screen.monitors[0]
            w = int(monitor.get("width", 0))
            h = int(monitor.get("height", 0))
            if w > 0 and h > 0:
                return w, h
    except Exception:
        pass

    return 1920, 1080


def _get_linux_foreground_window_info() -> Optional[Dict[str, Any]]:
    """Query active window info on Linux via xdotool (X11/XWayland)."""
    xdotool = shutil.which("xdotool")
    if not xdotool:
        return None

    try:
        win_res = subprocess.run(
            [xdotool, "getactivewindow"],
            capture_output=True,
            text=True,
            timeout=2,
            shell=False,
        )
        if win_res.returncode != 0 or not win_res.stdout.strip():
            return None
        win_id_str = win_res.stdout.strip().splitlines()[0].strip()
        try:
            win_id = int(win_id_str, 0)
        except ValueError:
            win_id = 0

        title = ""
        title_res = subprocess.run(
            [xdotool, "getactivewindow", "getwindowname"],
            capture_output=True,
            text=True,
            timeout=2,
            shell=False,
        )
        if title_res.returncode == 0:
            title = title_res.stdout.strip()

        pid_val = 0
        pid_res = subprocess.run(
            [xdotool, "getactivewindow", "getwindowpid"],
            capture_output=True,
            text=True,
            timeout=2,
            shell=False,
        )
        if pid_res.returncode == 0 and pid_res.stdout.strip().isdigit():
            pid_val = int(pid_res.stdout.strip())
        proc_name = _get_process_name(pid_val, fallback="unknown")

        geom: Optional[Dict[str, int]] = None
        geom_res = subprocess.run(
            [xdotool, "getactivewindow", "getwindowgeometry", "--shell"],
            capture_output=True,
            text=True,
            timeout=2,
            shell=False,
        )
        if geom_res.returncode == 0 and geom_res.stdout:
            parsed: Dict[str, int] = {}
            for line in geom_res.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    try:
                        parsed[k.strip()] = int(v.strip())
                    except ValueError:
                        pass
            w = parsed.get("WIDTH", 0)
            h = parsed.get("HEIGHT", 0)
            if w > 50 and h > 50:
                geom = {
                    "left": parsed.get("X", 0),
                    "top": parsed.get("Y", 0),
                    "width": w,
                    "height": h,
                }

        return {
            "hwnd": win_id,
            "title": title,
            "pid": pid_val,
            "process": proc_name,
            "rect": geom,
        }
    except Exception:
        return None


def get_foreground_window_info() -> Optional[Dict[str, Any]]:
    """Return hwnd, title, pid, process name, and bounding rect for the active foreground window."""
    if sys.platform != "win32":
        return _get_linux_foreground_window_info()

    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None

        length = user32.GetWindowTextLengthW(hwnd)
        buf_len = max(length + 1, 512)
        title_buf = ctypes.create_unicode_buffer(buf_len)
        user32.GetWindowTextW(hwnd, title_buf, buf_len)
        title = title_buf.value.strip()

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = _get_process_name(int(pid.value), fallback="unknown")

        geom: Optional[Dict[str, int]] = None
        rect = RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > 50 and h > 50:
                geom = {
                    "left": int(rect.left),
                    "top": int(rect.top),
                    "width": int(w),
                    "height": int(h),
                }

        return {
            "hwnd": int(hwnd),
            "title": title,
            "pid": int(pid.value),
            "process": proc_name,
            "rect": geom,
        }
    except Exception:
        return None


def get_active_window_geometry() -> Tuple[Optional[str], Optional[Dict[str, int]]]:
    """Return active foreground window (title, bounding geometry dict)."""
    info = get_foreground_window_info()
    if not info:
        return None, None
    return (info["title"] or "Active Window"), info["rect"]


def _enumerate_linux_windows(
    skip: Set[str],
    include_process: bool = True,
) -> List[Dict[str, Any]]:
    """Enumerate visible top-level windows on Linux via wmctrl or xdotool."""
    windows: List[Dict[str, Any]] = []
    wmctrl = shutil.which("wmctrl")
    if wmctrl:
        try:
            res = subprocess.run(
                [wmctrl, "-lp"],
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    parts = line.split(None, 4)
                    if len(parts) < 5:
                        continue
                    wid_hex, _desktop, pid_str, _host, title = parts
                    title = title.strip()
                    if not title or title in skip:
                        continue
                    try:
                        hwnd_val = int(wid_hex, 16)
                    except ValueError:
                        hwnd_val = 0
                    pid_val = int(pid_str) if pid_str.isdigit() else 0
                    proc_name = _get_process_name(pid_val, fallback="unknown") if include_process else "unknown"
                    windows.append(
                        {
                            "hwnd": hwnd_val,
                            "title": title,
                            "process": proc_name,
                            "pid": pid_val,
                        }
                    )
                return windows
        except Exception:
            pass

    xdotool = shutil.which("xdotool")
    if xdotool:
        try:
            res = subprocess.run(
                [xdotool, "search", "--onlyvisible", "--name", ""],
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
            )
            if res.returncode == 0:
                for wid_str in res.stdout.splitlines()[:40]:
                    wid_str = wid_str.strip()
                    if not wid_str:
                        continue
                    try:
                        t_res = subprocess.run(
                            [xdotool, "getwindowname", wid_str],
                            capture_output=True,
                            text=True,
                            timeout=1,
                            shell=False,
                        )
                        title = t_res.stdout.strip() if t_res.returncode == 0 else ""
                        if not title or title in skip:
                            continue
                        pid_val = 0
                        proc_name = "unknown"
                        if include_process:
                            p_res = subprocess.run(
                                [xdotool, "getwindowpid", wid_str],
                                capture_output=True,
                                text=True,
                                timeout=1,
                                shell=False,
                            )
                            if p_res.returncode == 0 and p_res.stdout.strip().isdigit():
                                pid_val = int(p_res.stdout.strip())
                                proc_name = _get_process_name(pid_val, fallback="unknown")
                        windows.append(
                            {
                                "hwnd": int(wid_str, 0),
                                "title": title,
                                "process": proc_name,
                                "pid": pid_val,
                            }
                        )
                    except Exception:
                        continue
        except Exception:
            pass

    return windows


def enumerate_visible_windows(
    skip_titles: Optional[Set[str]] = None,
    include_process: bool = True,
) -> List[Dict[str, Any]]:
    """Return visible top-level windows ordered front-to-back."""
    skip = skip_titles or set()
    if sys.platform != "win32":
        return _enumerate_linux_windows(skip=skip, include_process=include_process)

    windows: List[Dict[str, Any]] = []
    try:
        user32 = ctypes.windll.user32
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title in skip:
                return True

            pid_val = 0
            proc_name = "unknown"
            if include_process:
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                pid_val = int(pid.value)
                proc_name = _get_process_name(pid_val, fallback="unknown")

            windows.append(
                {
                    "hwnd": int(hwnd),
                    "title": title,
                    "process": proc_name,
                    "pid": pid_val,
                }
            )
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
    except Exception:
        return []
    return windows
