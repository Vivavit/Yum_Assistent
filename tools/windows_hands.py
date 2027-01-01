"""Cross-platform window discovery, focusing, and clipboard-backed typing tools."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from typing import Optional

from tools.win32_utils import enumerate_visible_windows

_SKIP_TITLES = {"Program Manager", "Screen Overlay"}
_SW_RESTORE = 9
_VK_RETURN = 0x0D
_VK_CONTROL = 0x11
_VK_ESCAPE = 0x1B
_VK_N = 0x4E
_VK_V = 0x56
_KEYEVENTF_KEYUP = 0x0002
_NEW_NOTE_APPS = {
    "notepad",
    "notepad++",
    "obsidian",
    "typora",
    "gedit",
    "kate",
    "mousepad",
    "gnome-text-editor",
    "text editor",
    "word",
    "winword",
    "code",
    "vs code",
    "visual studio code",
}
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _is_windows() -> bool:
    return sys.platform == "win32"


def _enumerate_windows() -> list[dict]:
    """Return visible top-level windows ordered front-to-back."""
    return enumerate_visible_windows(skip_titles=_SKIP_TITLES, include_process=True)


def _find_window(app_or_title: str) -> dict | None:
    """Return the front-most window matching process name or title."""
    query = app_or_title.strip().lower()
    if not query:
        return None
    query_stem = query[:-4] if query.endswith(".exe") else query

    for win in _enumerate_windows():
        proc = win["process"].lower()
        proc_stem = proc[:-4] if proc.endswith(".exe") else proc
        title = win["title"].lower()
        if query_stem in proc_stem or query in title:
            return win
    return None


def list_windows() -> str:
    """Return a concise numbered list of up to 25 visible open windows."""
    windows = _enumerate_windows()[:25]
    if not windows:
        if not _is_windows() and not (shutil.which("wmctrl") or shutil.which("xdotool")):
            return (
                "Window listing on Linux requires 'wmctrl' or 'xdotool'. "
                "Install with: sudo apt install wmctrl xdotool"
            )
        return "No visible windows found."

    lines = [
        f"{idx}. - {win['process']}: {win['title']}"
        for idx, win in enumerate(windows, start=1)
    ]
    return "\n".join(lines)


def _focus_hwnd(hwnd: int) -> bool:
    """Restore if minimized and bring the target window handle/id to the foreground."""
    if not hwnd:
        return False

    if not _is_windows():
        xdotool = shutil.which("xdotool")
        if xdotool:
            try:
                res = subprocess.run(
                    [xdotool, "windowactivate", "--sync", str(hwnd)],
                    capture_output=True,
                    timeout=3,
                    shell=False,
                )
                if res.returncode == 0:
                    return True
            except Exception:
                pass
        wmctrl = shutil.which("wmctrl")
        if wmctrl:
            try:
                res = subprocess.run(
                    [wmctrl, "-i", "-a", hex(hwnd)],
                    capture_output=True,
                    timeout=3,
                    shell=False,
                )
                return res.returncode == 0
            except Exception:
                pass
        return False

    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)

    fg_hwnd = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached = False

    try:
        if fg_thread and target_thread and fg_thread != target_thread:
            attached = bool(user32.AttachThreadInput(fg_thread, target_thread, True))
        user32.BringWindowToTop(hwnd)
        return bool(user32.SetForegroundWindow(hwnd))
    finally:
        if attached:
            user32.AttachThreadInput(fg_thread, target_thread, False)


def focus_window(app_or_title: str) -> str:
    """Focus the first open window matching an application name or window title."""
    if not isinstance(app_or_title, str) or not app_or_title.strip():
        return "Please specify an application name or window title to focus."

    match = _find_window(app_or_title)
    if match is None:
        return (
            f"No open window matched '{app_or_title}'.\n"
            f"Open windows:\n{list_windows()}"
        )

    if not _focus_hwnd(match["hwnd"]):
        return f"Found {match['process']} ({match['title']}), but could not bring it to the foreground."

    return f"Focused {match['process']}: {match['title']}"


def _send_key(vk_code: int, key_up: bool = False) -> None:
    """Send a single virtual-key press or release via Win32 keybd_event."""
    if not _is_windows():
        return
    flags = _KEYEVENTF_KEYUP if key_up else 0
    ctypes.windll.user32.keybd_event(vk_code, 0, flags, 0)


def _send_return() -> None:
    """Send an Enter/Return keypress on Windows or Linux."""
    if _is_windows():
        _send_key(_VK_RETURN)
        _send_key(_VK_RETURN, key_up=True)
        return
    xdotool = shutil.which("xdotool")
    if not xdotool:
        raise OSError("Keyboard automation on Linux requires 'xdotool'. Install with: sudo apt install xdotool")
    subprocess.run(
        [xdotool, "key", "--clearmodifiers", "Return"],
        timeout=3,
        shell=False,
        check=True,
    )


def _paste_and_maybe_enter(press_enter: bool) -> None:
    """Simulate Ctrl+V and optionally Enter on Windows or Linux."""
    if not _is_windows():
        xdotool = shutil.which("xdotool")
        if not xdotool:
            raise OSError(
                "Typing automation on Linux requires 'xdotool'. Install with: sudo apt install xdotool"
            )
        subprocess.run(
            [xdotool, "key", "--clearmodifiers", "ctrl+v"],
            timeout=3,
            shell=False,
            check=True,
        )
        time.sleep(0.1)
        if press_enter:
            _send_return()
        return

    _send_key(_VK_CONTROL)
    _send_key(_VK_V)
    _send_key(_VK_V, key_up=True)
    _send_key(_VK_CONTROL, key_up=True)
    time.sleep(0.1)
    if press_enter:
        _send_return()


def _linux_clipboard_read_cmd() -> Optional[list[str]]:
    prefer_wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    candidates = [
        ("wl-paste", ["--no-newline"]),
        ("xclip", ["-o", "-selection", "clipboard"]),
        ("xsel", ["--clipboard", "--output"]),
    ]
    if not prefer_wayland:
        candidates = [candidates[1], candidates[2], candidates[0]]
    for binary, args in candidates:
        exe = shutil.which(binary)
        if exe:
            return [exe, *args]
    return None


def _linux_clipboard_write_cmd() -> Optional[list[str]]:
    prefer_wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    candidates = [
        ("wl-copy", []),
        ("xclip", ["-i", "-selection", "clipboard"]),
        ("xsel", ["--clipboard", "--input"]),
    ]
    if not prefer_wayland:
        candidates = [candidates[1], candidates[2], candidates[0]]
    for binary, args in candidates:
        exe = shutil.which(binary)
        if exe:
            return [exe, *args]
    return None


def _get_clipboard_text() -> Optional[str]:
    """Read current clipboard text so it can be restored after pasting."""
    if not _is_windows():
        cmd = _linux_clipboard_read_cmd()
        if not cmd:
            return None
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                timeout=4,
                shell=False,
            )
            if res.returncode == 0 and res.stdout is not None:
                return res.stdout.decode("utf-8", errors="replace")
        except (subprocess.SubprocessError, OSError):
            pass
        return None

    try:
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw",
            ],
            capture_output=True,
            timeout=5,
            shell=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        if res.returncode == 0 and res.stdout is not None:
            decoded = res.stdout.decode("utf-8", errors="replace")
            # PowerShell appends one trailing CRLF/LF to stdout output of Get-Clipboard -Raw
            if decoded.endswith("\r\n"):
                decoded = decoded[:-2]
            elif decoded.endswith("\n"):
                decoded = decoded[:-1]
            return decoded
    except (subprocess.SubprocessError, OSError):
        pass
    return None


def _set_clipboard_text(value: Optional[str]) -> None:
    """Write text to clipboard, or clear clipboard when value is empty/None."""
    if not _is_windows():
        cmd = _linux_clipboard_write_cmd()
        if not cmd:
            raise OSError(
                "Clipboard automation on Linux requires 'wl-copy' (Wayland) or 'xclip'/'xsel' (X11). "
                "Install with: sudo apt install xclip wl-clipboard"
            )
        payload = (value or "").encode("utf-8")
        subprocess.run(
            cmd,
            input=payload,
            timeout=4,
            shell=False,
            check=bool(value),
        )
        return

    if value:
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$input | Set-Clipboard",
            ],
            input=value.encode("utf-8"),
            timeout=5,
            shell=False,
            creationflags=_CREATE_NO_WINDOW,
            check=True,
        )
    else:
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Set-Clipboard -Value $null",
            ],
            timeout=5,
            shell=False,
            creationflags=_CREATE_NO_WINDOW,
            check=False,
        )


def type_in_app(app_or_title: str, text: str, press_enter: bool = False) -> str:
    """Focus or launch an app window, copy text to clipboard, paste it, and restore clipboard."""
    if not isinstance(app_or_title, str) or not app_or_title.strip():
        return "Please specify an application name or window title."
    if not isinstance(text, str) or not text:
        return "Text to type must be a non-empty string."

    match = _find_window(app_or_title)
    if match is None:
        from tools.system_tools import open_application

        launch_msg = open_application(app_or_title)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            time.sleep(0.25)
            match = _find_window(app_or_title)
            if match is not None:
                break
        if match is None:
            return f"Could not find an open window for '{app_or_title}'. {launch_msg}"

    if not _focus_hwnd(match["hwnd"]):
        return f"Found {match['process']} ({match['title']}), but could not focus it."

    time.sleep(0.25)

    previous_clipboard = _get_clipboard_text()
    try:
        _set_clipboard_text(text)
    except (subprocess.SubprocessError, OSError) as exc:
        return f"Failed to copy text to clipboard: {exc}"

    try:
        _paste_and_maybe_enter(press_enter)
        time.sleep(0.1)
    except (subprocess.SubprocessError, OSError) as exc:
        return f"Failed to paste text: {exc}"
    finally:
        try:
            _set_clipboard_text(previous_clipboard)
        except (subprocess.SubprocessError, OSError):
            pass

    target_name = match["process"][:-4] if match["process"].lower().endswith(".exe") else match["process"]
    return f"Typed {len(text)} characters into {target_name}."


def _escape_pressed() -> bool:
    """Return True if the user is holding/pressed Escape to abort live typing."""
    if not _is_windows():
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(_VK_ESCAPE) & 0x8001)
    except Exception:
        return False


def _chunk_for_live_typing(text: str, words_per_chunk: int = 4) -> list[tuple[str, bool]]:
    """Split text into small visible chunks as (chunk_text, needs_newline) tuples."""
    chunks: list[tuple[str, bool]] = []
    lines = text.splitlines()
    for line_idx, line in enumerate(lines):
        has_nl = line_idx < len(lines) - 1
        if not line:
            chunks.append(("", has_nl))
            continue
        tokens = line.split(" ")
        for start in range(0, len(tokens), words_per_chunk):
            part = " ".join(tokens[start : start + words_per_chunk])
            is_last_on_line = (start + words_per_chunk) >= len(tokens)
            if not is_last_on_line:
                part += " "
            chunks.append((part, has_nl and is_last_on_line))
    return chunks


def _open_new_document_tab() -> None:
    """Send Ctrl+N to open a fresh new note/tab in an already-open editor."""
    try:
        if not _is_windows():
            xdotool = shutil.which("xdotool")
            if xdotool:
                subprocess.run(
                    [xdotool, "key", "--clearmodifiers", "ctrl+n"],
                    timeout=3,
                    shell=False,
                    check=False,
                )
            return
        _send_key(_VK_CONTROL)
        _send_key(_VK_N)
        _send_key(_VK_N, key_up=True)
        _send_key(_VK_CONTROL, key_up=True)
    except Exception:
        pass


def write_in_app(
    text: str,
    app: str = "notepad",
    live_typing: bool = True,
    press_enter: bool = False,
    new_note: bool = True,
) -> str:
    """Open or focus an app (default Notepad/text editor), open a new note/tab when already open, and visibly stream text into it (Esc to cancel)."""
    if not isinstance(text, str) or not text.strip():
        return "Text to write must be a non-empty string."

    target_app = (app or "notepad").strip()
    was_already_open = True
    match = _find_window(target_app)
    if match is None:
        was_already_open = False
        from tools.system_tools import open_application

        launch_msg = open_application(target_app)
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            time.sleep(0.25)
            match = _find_window(target_app)
            if match is not None:
                break
        if match is None:
            return f"Could not find or open a window for '{target_app}'. {launch_msg}"

    # Verify focus (retry once if OS delayed foreground activation)
    focused = _focus_hwnd(match["hwnd"])
    if focused:
        time.sleep(0.25)
        if _is_windows():
            try:
                fg = ctypes.windll.user32.GetForegroundWindow()
                if fg and fg != match["hwnd"]:
                    focused = _focus_hwnd(match["hwnd"])
                    time.sleep(0.2)
            except Exception:
                pass
    if not focused:
        return f"Found {match['process']} ({match['title']}), but could not bring it into focus."

    # Open a brand-new tab/note (Ctrl+N) when writing into an already-open note/text editor
    target_lower = target_app.lower()
    proc_stem = (match.get("process") or "").lower().removesuffix(".exe")
    if new_note and was_already_open and (target_lower in _NEW_NOTE_APPS or proc_stem in _NEW_NOTE_APPS):
        _open_new_document_tab()
        time.sleep(0.25)

    if not live_typing:
        return type_in_app(target_app, text, press_enter=press_enter)

    previous_clipboard = _get_clipboard_text()
    written_chars = 0
    aborted = False
    try:
        chunks = _chunk_for_live_typing(text)
        for idx, (chunk, send_nl) in enumerate(chunks):
            if _escape_pressed():
                aborted = True
                break
            if chunk:
                _set_clipboard_text(chunk)
                _paste_and_maybe_enter(send_nl or (press_enter and idx == len(chunks) - 1))
                written_chars += len(chunk)
            elif send_nl:
                _send_return()
            time.sleep(0.06)
    except (subprocess.SubprocessError, OSError) as exc:
        return f"Writing into '{target_app}' stopped after {written_chars} chars: {exc}"
    finally:
        try:
            _set_clipboard_text(previous_clipboard)
        except (subprocess.SubprocessError, OSError):
            pass

    target_name = match["process"][:-4] if match["process"].lower().endswith(".exe") else match["process"]
    if aborted:
        return f"Stopped writing into {target_name} on Escape ({written_chars}/{len(text)} chars written)."
    return f"Wrote {written_chars} characters live into {target_name}."
