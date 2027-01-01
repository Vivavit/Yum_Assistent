"""
Cross-platform system tools: application control, audio volume, system info, and active window.
Uses Win32/pycaw on Windows and wpctl/pactl/amixer/xdg-open/psutil on Linux.
"""

import ctypes
import difflib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import psutil

if sys.platform == "win32":
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError:
        AudioUtilities = None
else:
    AudioUtilities = None

from config import (
    APPLICATIONS,
    CLOSEABLE_PROCESSES,
    CONFIRMATION_TIMEOUT_SECONDS,
)
from tools.audit import audit_tool_event

PENDING_CLOSE = None

_LINUX_APP_CANDIDATES: Dict[str, List[str]] = {
    "firefox": ["firefox", "firefox-esr"],
    "mozilla firefox": ["firefox", "firefox-esr"],
    "chromium": ["chromium", "chromium-browser"],
    "files": ["xdg-open", "nautilus", "dolphin", "thunar", "nemo", "pcmanfm"],
    "file explorer": ["xdg-open", "nautilus", "dolphin", "thunar", "nemo", "pcmanfm"],
    "file manager": ["xdg-open", "nautilus", "dolphin", "thunar", "nemo", "pcmanfm"],
    "notepad": ["gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma", "leafpad"],
    "text editor": ["gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma"],
    "calculator": ["gnome-calculator", "kcalc", "galculator", "qalculate-gtk", "mate-calc", "xcalc"],
    "calc": ["gnome-calculator", "kcalc", "galculator", "qalculate-gtk", "mate-calc", "xcalc"],
    "terminal": [
        "x-terminal-emulator",
        "gnome-terminal",
        "konsole",
        "xfce4-terminal",
        "alacritty",
        "kitty",
        "wezterm",
        "tilix",
        "xterm",
    ],
    "console": ["x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"],
    "discord": ["discord", "discord-canary", "flatpak"],
    "spotify": ["spotify"],
    "vlc": ["vlc"],
}

_LINUX_CLOSEABLE_PROCESSES: Dict[str, Set[str]] = {
    "notepad": {"gedit", "kate", "mousepad", "xed", "gnome-text-editor", "pluma", "leafpad"},
    "calculator": {"gnome-calculator", "kcalc", "galculator", "qalculate-gtk", "mate-calc", "xcalc"},
    "chrome": {"chrome", "google-chrome", "chromium", "chromium-browser"},
    "chromium": {"chromium", "chromium-browser"},
    "firefox": {"firefox", "firefox-bin", "firefox-esr"},
    "vs code": {"code"},
    "code": {"code"},
    "brave": {"brave", "brave-browser"},
    "telegram": {"telegram-desktop", "telegram"},
    "terminal": {"gnome-terminal", "konsole", "xfce4-terminal", "alacritty", "kitty", "xterm"},
    "discord": {"discord"},
    "spotify": {"spotify"},
    "vlc": {"vlc"},
}


def _is_windows() -> bool:
    return sys.platform == "win32"


def _set_volume_linux(level: int) -> str:
    pct = int(level)
    wpctl = shutil.which("wpctl")
    if wpctl:
        try:
            proc = subprocess.run(
                [wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0:
                return f"Volume is now {pct} percent."
        except Exception:
            pass

    pactl = shutil.which("pactl")
    if pactl:
        try:
            proc = subprocess.run(
                [pactl, "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0:
                return f"Volume is now {pct} percent."
        except Exception:
            pass

    amixer = shutil.which("amixer")
    if amixer:
        try:
            proc = subprocess.run(
                [amixer, "-q", "sset", "Master", f"{pct}%"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0:
                return f"Volume is now {pct} percent."
        except Exception:
            pass

    return (
        "I couldn't change the volume on Linux: none of 'wpctl', 'pactl', or 'amixer' were found. "
        "Install PipeWire (wireplumber) or PulseAudio utilities (pulseaudio-utils)."
    )


def _get_volume_linux() -> str:
    wpctl = shutil.which("wpctl")
    if wpctl:
        try:
            proc = subprocess.run(
                [wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout:
                m = re.search(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", proc.stdout)
                if m:
                    level = round(float(m.group(1)) * 100)
                    return f"Volume is currently {level} percent."
        except Exception:
            pass

    pactl = shutil.which("pactl")
    if pactl:
        try:
            proc = subprocess.run(
                [pactl, "get-sink-volume", "@DEFAULT_SINK@"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout:
                m = re.search(r"(\d+)%", proc.stdout)
                if m:
                    return f"Volume is currently {int(m.group(1))} percent."
        except Exception:
            pass

    amixer = shutil.which("amixer")
    if amixer:
        try:
            proc = subprocess.run(
                [amixer, "sget", "Master"],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout:
                m = re.search(r"\[(\d+)%\]", proc.stdout)
                if m:
                    return f"Volume is currently {int(m.group(1))} percent."
        except Exception:
            pass

    return (
        "I couldn't read the volume on Linux: none of 'wpctl', 'pactl', or 'amixer' were found."
    )


def set_volume(level: int) -> str:
    """Set the default system output volume to a percentage from 0 to 100."""
    if isinstance(level, bool) or not isinstance(level, (int, float)):
        return "Volume must be a number from 0 to 100."
    if not 0 <= level <= 100:
        return "Volume must be between 0 and 100."

    if not _is_windows():
        return _set_volume_linux(int(level))

    if AudioUtilities is None:
        return "I couldn't change the volume: pycaw is not installed."

    try:
        device = AudioUtilities.GetSpeakers()
        volume = device.EndpointVolume
        volume.SetMasterVolumeLevelScalar(float(level) / 100, None)
        return f"Volume is now {int(level)} percent."
    except Exception as error:
        return f"I couldn't change the volume: {error}"


def get_volume() -> str:
    """Read the current default system output volume."""
    if not _is_windows():
        return _get_volume_linux()

    if AudioUtilities is None:
        return "I couldn't read the volume: pycaw is not installed."

    try:
        device = AudioUtilities.GetSpeakers()
        volume = device.EndpointVolume
        level = round(volume.GetMasterVolumeLevelScalar() * 100)
        return f"Volume is currently {level} percent."
    except Exception as error:
        return f"I couldn't read the volume: {error}"


def find_chrome() -> Optional[str]:
    """Find Chrome/Chromium in common Windows or Linux installation locations."""
    if not _is_windows():
        possible_paths = [
            shutil.which("google-chrome"),
            shutil.which("google-chrome-stable"),
            shutil.which("chromium"),
            shutil.which("chromium-browser"),
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/snap/bin/chromium",
        ]
    else:
        possible_paths = [
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
        ]
    for path in possible_paths:
        if path and os.path.isfile(path):
            return path
    return None


def find_vscode() -> Optional[str]:
    """Find VS Code installation on Windows or Linux."""
    if not _is_windows():
        possible_paths = [
            shutil.which("code"),
            "/usr/bin/code",
            "/snap/bin/code",
            "/usr/share/code/bin/code",
        ]
    else:
        possible_paths = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Microsoft VS Code", "Code.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Microsoft VS Code", "Code.exe"),
            shutil.which("code"),
            shutil.which("code.exe"),
        ]
    for path in possible_paths:
        if path and os.path.isfile(path):
            return path
    return None


def find_brave() -> Optional[str]:
    """Find Brave in common Windows or Linux installation locations."""
    if not _is_windows():
        possible_paths = [
            shutil.which("brave-browser"),
            shutil.which("brave"),
            "/usr/bin/brave-browser",
            "/usr/bin/brave",
            "/snap/bin/brave",
        ]
    else:
        possible_paths = [
            os.path.join(os.environ.get("PROGRAMFILES", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            shutil.which("brave.exe"),
        ]
    for path in possible_paths:
        if path and os.path.isfile(path):
            return path
    return None


def find_telegram() -> Optional[str]:
    """Find Telegram Desktop installation on Windows or Linux."""
    if not _is_windows():
        possible_paths = [
            shutil.which("telegram-desktop"),
            shutil.which("Telegram"),
            "/usr/bin/telegram-desktop",
            "/snap/bin/telegram-desktop",
        ]
    else:
        possible_paths = [
            os.path.join(os.environ.get("APPDATA", ""), "Telegram Desktop", "Telegram.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Telegram Desktop", "Telegram.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Telegram Desktop", "Telegram.exe"),
            shutil.which("Telegram.exe"),
        ]
    for path in possible_paths:
        if path and os.path.isfile(path):
            return path
    return None


def _find_linux_desktop_application(normalized_name: str) -> Optional[Tuple[str, str]]:
    """Search XDG .desktop files on Linux for an installed application matching normalized_name."""
    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    user_apps = (
        Path(xdg_data_home).expanduser() / "applications"
        if xdg_data_home
        else Path.home() / ".local" / "share" / "applications"
    )
    search_dirs = [
        user_apps,
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
    ]
    candidates: List[Tuple[str, str, float]] = []

    for app_dir in search_dirs:
        if not app_dir.is_dir():
            continue
        try:
            desktop_files = list(app_dir.glob("*.desktop"))
        except OSError:
            continue
        for desktop_file in desktop_files:
            try:
                content = desktop_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            name = ""
            exec_cmd = ""
            in_entry = False
            for line in content.splitlines():
                stripped = line.strip()
                if stripped.startswith("["):
                    in_entry = stripped == "[Desktop Entry]"
                    continue
                if not in_entry:
                    continue
                if stripped.startswith("Name=") and not name:
                    name = stripped.split("=", 1)[1].strip()
                elif stripped.startswith("Exec=") and not exec_cmd:
                    exec_cmd = stripped.split("=", 1)[1].strip()
            if not name or not exec_cmd:
                continue
            normalized_entry = " ".join(name.lower().split())
            if normalized_entry == normalized_name:
                return name, exec_cmd
            if normalized_name in normalized_entry or normalized_entry in normalized_name:
                candidates.append((name, exec_cmd, 1.0))
            else:
                score = difflib.SequenceMatcher(None, normalized_name, normalized_entry).ratio()
                if score >= 0.75:
                    candidates.append((name, exec_cmd, score))

    if not candidates:
        return None
    name, exec_cmd, _ = max(candidates, key=lambda c: c[2])
    return name, exec_cmd


def find_registered_application(application: str) -> Optional[Tuple[str, str]]:
    """Find an installed app from Windows Start Menu or Linux XDG .desktop entries."""
    if not isinstance(application, str):
        return None

    normalized_name = " ".join(application.lower().split())
    if not normalized_name or any(char in normalized_name for char in "&|;<>\"'/\\:"):
        return None

    if not _is_windows():
        return _find_linux_desktop_application(normalized_name)

    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "Get-StartApps | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
            check=True,
        )
        entries = json.loads(result.stdout or "[]")
        if isinstance(entries, dict):
            entries = [entries]
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None

    candidates = []
    for entry in entries:
        name = entry.get("Name", "")
        app_id = entry.get("AppID", "")
        normalized_entry = " ".join(name.lower().split())
        if not name or not app_id:
            continue
        if normalized_entry == normalized_name:
            return name, app_id
        if normalized_name in normalized_entry or normalized_entry in normalized_name:
            candidates.append((name, app_id, 1.0))
        else:
            score = difflib.SequenceMatcher(None, normalized_name, normalized_entry).ratio()
            if score >= 0.75:
                candidates.append((name, app_id, score))

    if not candidates:
        return None
    name, app_id, _ = max(candidates, key=lambda candidate: candidate[2])
    return name, app_id


def _resolve_linux_application_command(application: str, normalized_name: str) -> Tuple[Optional[List[str]], str]:
    """Resolve an application name, URL, or path into a Linux launch command."""
    raw = application.strip()

    # Open URLs or existing paths directly via xdg-open
    if raw.startswith(("http://", "https://")) or (
        any(sep in raw for sep in ("/", "~")) and Path(raw).expanduser().exists()
    ):
        opener = shutil.which("xdg-open")
        if opener:
            target = raw if raw.startswith(("http://", "https://")) else str(Path(raw).expanduser())
            return [opener, target], raw

    if normalized_name in {"google chrome", "chrome"}:
        chrome_path = find_chrome()
        return ([chrome_path], normalized_name) if chrome_path else (None, normalized_name)
    if normalized_name in {"visual studio code", "vs code", "code"}:
        vscode_path = find_vscode()
        return ([vscode_path], normalized_name) if vscode_path else (None, normalized_name)
    if normalized_name in {"brave", "brave browser", "browser", "web browser", "internet", "the browser"}:
        browser_path = find_brave() or find_chrome() or shutil.which("firefox")
        return ([browser_path], normalized_name) if browser_path else (None, normalized_name)
    if normalized_name == "telegram":
        telegram_path = find_telegram()
        return ([telegram_path], normalized_name) if telegram_path else (None, normalized_name)

    if normalized_name in _LINUX_APP_CANDIDATES:
        for candidate in _LINUX_APP_CANDIDATES[normalized_name]:
            exe = shutil.which(candidate)
            if exe:
                if candidate == "xdg-open" and normalized_name in {"files", "file explorer", "file manager"}:
                    return [exe, str(Path.home())], normalized_name
                return [exe], normalized_name

    # Direct binary on PATH
    if " " not in normalized_name and not any(ch in normalized_name for ch in "&|;<>\"'/\\:"):
        direct = shutil.which(normalized_name)
        if direct:
            return [direct], normalized_name

    # Registered .desktop entry
    registered = find_registered_application(application)
    if registered:
        display_name, exec_line = registered
        try:
            tokens = [tok for tok in shlex.split(exec_line) if not tok.startswith("%")]
            if tokens:
                return tokens, display_name
        except ValueError:
            pass

    return None, normalized_name


def open_application(application: str) -> str:
    """Launch an approved application on Windows or Linux."""
    if not isinstance(application, str):
        return "I need the name of an application to open."

    normalized_name = " ".join(application.lower().split())

    if not _is_windows():
        command, display_name = _resolve_linux_application_command(application, normalized_name)
        if command is None:
            return (
                f"I can't open '{application}'. "
                "I couldn't find a matching installed app on Linux."
            )
        try:
            print(f"\n[TOOL] Launching application: {display_name}")
            print(f"[TOOL] Command: {command}")
            subprocess.Popen(command, shell=False, start_new_session=True)
        except FileNotFoundError:
            return f"I couldn't find {display_name} on this PC."
        except OSError as error:
            return f"I couldn't open {display_name}: {error}"
        except Exception as error:
            return f"Something went wrong opening {display_name}: {error}"
        return (
            f"Launch request succeeded for {display_name}. "
            f"The application should now be opening."
        )

    if normalized_name in {"google chrome", "chrome"}:
        chrome_path = find_chrome()
        command = [chrome_path] if chrome_path else ["chrome.exe"]
    elif normalized_name in {"visual studio code", "vs code"}:
        vscode_path = find_vscode()
        command = [vscode_path] if vscode_path else ["code.exe"]
    elif normalized_name in {"brave", "brave browser", "browser", "web browser", "internet", "the browser"}:
        brave_path = find_brave()
        command = [brave_path] if brave_path else ["brave.exe"]
    elif normalized_name == "telegram":
        telegram_path = find_telegram()
        command = [telegram_path] if telegram_path else ["Telegram.exe"]
    else:
        command = APPLICATIONS.get(normalized_name)

    if command is None:
        registered = find_registered_application(application)
        if registered:
            display_name, app_id = registered
            command = [
                os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe"),
                f"shell:AppsFolder\\{app_id}",
            ]
            normalized_name = display_name

    if command is None:
        return (
            f"I can't open '{application}'. "
            "I couldn't find a matching installed app in Windows."
        )

    try:
        print(f"\n[TOOL] Launching application: {normalized_name}")
        print(f"[TOOL] Command: {command}")
        subprocess.Popen(command, shell=False)
    except FileNotFoundError:
        return f"I couldn't find {normalized_name} on this PC."
    except OSError as error:
        return f"I couldn't open {normalized_name}: {error}"
    except Exception as error:
        return f"Something went wrong opening {normalized_name}: {error}"

    return (
        f"Launch request succeeded for {normalized_name}. "
        f"The application should now be opening."
    )


def _get_closeable_map() -> Dict[str, Set[str]]:
    if _is_windows():
        return CLOSEABLE_PROCESSES
    merged: Dict[str, Set[str]] = {
        k: {p.lower() for p in v} | {p.lower().removesuffix(".exe") for p in v}
        for k, v in CLOSEABLE_PROCESSES.items()
    }
    for k, v in _LINUX_CLOSEABLE_PROCESSES.items():
        merged.setdefault(k, set()).update(v)
    return merged


def request_close_application(application: str) -> str:
    """Ask for confirmation before closing an approved user application."""
    global PENDING_CLOSE
    if not isinstance(application, str):
        return "I need the name of an application to close."

    closeable = _get_closeable_map()
    normalized_name = " ".join(application.lower().split())
    if normalized_name not in closeable:
        allowed = ", ".join(closeable)
        return f"I can't close '{application}'. Try one of: {allowed}."

    PENDING_CLOSE = {
        "application": normalized_name,
        "expires_at": time.monotonic() + CONFIRMATION_TIMEOUT_SECONDS,
    }
    result = f"Should I close {normalized_name}? Please say yes or no."
    audit_tool_event("close_application", {"application": normalized_name}, result)
    return result


def confirm_close_response(text: str) -> Optional[str]:
    """Resolve the pending close request from a strict yes/no response."""
    global PENDING_CLOSE
    if PENDING_CLOSE is None:
        return None

    if time.monotonic() >= PENDING_CLOSE["expires_at"]:
        application = PENDING_CLOSE["application"]
        PENDING_CLOSE = None
        result = "The close request expired, so I left the application alone."
        audit_tool_event("close_application", {"application": application, "confirmed": False}, result)
        return result

    normalized_text = " ".join(text.lower().split()) if isinstance(text, str) else ""
    affirmative = re.match(
        r"^(?:yes|yeah|yep|sure|okay|ok|do it|go ahead)(?:\b|,|\.)",
        normalized_text,
    )
    if affirmative:
        application = PENDING_CLOSE["application"]
        PENDING_CLOSE = None
        closeable = _get_closeable_map()
        process_names = closeable.get(application, set())
        closed = []
        for process in psutil.process_iter(["name"]):
            try:
                process_name = (process.info.get("name") or "").lower()
                if process_name in process_names:
                    process.terminate()
                    closed.append(process_name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if not closed:
            result = f"I couldn't find {application} running, so I left it alone."
        else:
            result = f"I closed {application}."
        audit_tool_event("close_application", {"application": application, "confirmed": True}, result)
        return result

    negative = re.match(
        r"^(?:no|no thanks|cancel|stop|don't)(?:\b|,|\.)",
        normalized_text,
    )
    if negative:
        PENDING_CLOSE = None
        result = "Okay, I left the application open."
        audit_tool_event("close_application", {"confirmed": False}, result)
        return result

    return "I still need a clear yes or no before closing anything."


def get_system_info(info_type: str) -> str:
    """Return one approved, read-only piece of system information."""
    if not isinstance(info_type, str):
        return "I need to know which system information you want."

    normalized_type = " ".join(info_type.lower().split())
    if normalized_type in ("all", "summary", "status", "info"):
        parts = [
            get_system_info("time"),
            get_system_info("date"),
            get_system_info("memory"),
            get_system_info("computer"),
        ]
        return " ".join(parts)
    if normalized_type == "time":
        return f"The time is {datetime.now().strftime('%I:%M %p').lstrip('0')}."
    if normalized_type == "date":
        return f"Today is {datetime.now().strftime('%A, %B %d, %Y')}."
    if normalized_type == "computer":
        return f"The computer name is {socket.gethostname()}."
    if normalized_type == "memory":
        if not _is_windows():
            try:
                vm = psutil.virtual_memory()
                used_gb = (vm.total - vm.available) / 1024**3
                total_gb = vm.total / 1024**3
                return (
                    f"Memory usage is {round(vm.percent)} percent, "
                    f"about {used_gb:.1f} of {total_gb:.1f} gigabytes."
                )
            except Exception:
                return "I couldn't read the memory status."

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("memory_load", ctypes.c_ulong),
                ("total_physical", ctypes.c_ulonglong),
                ("available_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            used_gb = (status.total_physical - status.available_physical) / 1024**3
            total_gb = status.total_physical / 1024**3
            return f"Memory usage is {status.memory_load} percent, about {used_gb:.1f} of {total_gb:.1f} gigabytes."
        return "I couldn't read the memory status."

    if normalized_type == "battery":
        if not _is_windows():
            try:
                batt = psutil.sensors_battery()
                if batt is None:
                    return "Couldn't detect a battery. The computer may be plugged in without one."
                power_source = "plugged in" if batt.power_plugged else "running on battery"
                return f"Battery is at {round(batt.percent)} percent and the computer is {power_source}."
            except Exception:
                return "I couldn't read the battery status."

        class PowerStatus(ctypes.Structure):
            _fields_ = [
                ("ac_line_status", ctypes.c_ubyte),
                ("battery_flag", ctypes.c_ubyte),
                ("battery_percent", ctypes.c_ubyte),
                ("system_status", ctypes.c_ubyte),
                ("battery_life_seconds", ctypes.c_ulong),
                ("battery_full_life_seconds", ctypes.c_ulong),
            ]

        status = PowerStatus()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            if status.battery_percent == 255:
                return "Windows couldn't detect a battery. The computer may be plugged in without one."
            power_source = "plugged in" if status.ac_line_status == 1 else "running on battery"
            return f"Battery is at {status.battery_percent} percent and the computer is {power_source}."
        return "I couldn't read the battery status."

    return "I can report time, date, battery, memory, or computer name."


def get_active_window() -> str:
    """Return the title and process name of the current foreground window."""
    from tools.win32_utils import get_foreground_window_info

    try:
        info = get_foreground_window_info()
        if not info:
            return "I couldn't find the active window."
        title = info["title"] or "Untitled window"
        process_name = info["process"] if info["process"] != "unknown" else "unknown process"
        return f"The active window is {title}, running in {process_name}."
    except Exception as error:
        return f"I couldn't read the active window: {error}"
