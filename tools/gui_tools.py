"""
Cross-platform GUI Automation and Workspace Mode Presets Engine for Yum.
Uses Win32 mouse/keyboard event injection on Windows and xdotool on Linux.
"""

import ctypes
import shutil
import subprocess
import sys
import time
from typing import List, Optional

# Mouse Event Flags
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_ABSOLUTE = 0x8000

# Virtual Keys for Hotkeys (Win32)
VK_MAP = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "windows": 0x5B,
    "super": 0x5B,
    "tab": 0x09,
    "enter": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f5": 0x74,
    "f11": 0x7A,
}

_XDOTOOL_KEY_MAP = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "alt",
    "shift": "shift",
    "win": "Super_L",
    "windows": "Super_L",
    "super": "Super_L",
    "tab": "Tab",
    "enter": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "space": "space",
    "backspace": "BackSpace",
    "delete": "Delete",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "f5": "F5",
    "f11": "F11",
}


def gui_click(x: int, y: int, button: str = "left", double_click: bool = False) -> str:
    """
    Move mouse to screen coordinates (X, Y) and click.
    
    Args:
        x: Screen X coordinate in pixels.
        y: Screen Y coordinate in pixels.
        button: 'left', 'right', or 'middle'.
        double_click: If True, performs a double click.
    """
    btn = button.lower().strip()

    if sys.platform != "win32":
        xdotool = shutil.which("xdotool")
        if not xdotool:
            return "GUI click on Linux requires 'xdotool'. Install with: sudo apt install xdotool"
        btn_num = {"left": "1", "middle": "2", "right": "3"}.get(btn, "1")
        clicks = "2" if double_click else "1"
        try:
            subprocess.run(
                [xdotool, "mousemove", "--sync", str(int(x)), str(int(y)), "click", "--repeat", clicks, btn_num],
                timeout=5,
                check=True,
                capture_output=True,
                shell=False,
            )
            return f"Clicked {button} button at ({x}, {y})."
        except Exception as e:
            return f"Error clicking via xdotool: {e}"

    user32 = ctypes.windll.user32
    # Move cursor
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)

    if btn == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    elif btn == "middle":
        down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
    else:
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

    clicks = 2 if double_click else 1
    for _ in range(clicks):
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.02)
        user32.mouse_event(up, 0, 0, 0, 0)
        if double_click:
            time.sleep(0.1)

    return f"Clicked {button} button at ({x}, {y})."


def gui_type(text: str) -> str:
    """
    Type text directly into the currently focused window.
    
    Args:
        text: Text string to type.
    """
    if not text:
        return "No text specified to type."

    if sys.platform != "win32":
        xdotool = shutil.which("xdotool")
        if not xdotool:
            return "GUI typing on Linux requires 'xdotool'. Install with: sudo apt install xdotool"
        try:
            subprocess.run(
                [xdotool, "type", "--clearmodifiers", "--delay", "12", "--", text],
                timeout=10,
                check=True,
                capture_output=True,
                shell=False,
            )
            return f"Typed: '{text}'"
        except Exception as e:
            return f"Error typing text via xdotool: {e}"

    # SendKeys requires escaping special characters (+, ^, %, ~, (, ), {, }, [, ])
    # by wrapping them in braces: {+}, {^}, {%}, {~}, {(}, {)}, {{}, {}}, {[}, {]}
    special_chars = {
        "{": "{{}",
        "}": "{}}",
        "+": "{+}",
        "^": "{^}",
        "%": "{%}",
        "~": "{~}",
        "(": "{(}",
        ")": "{)}",
        "[": "{[}",
        "]": "{]}",
        "\n": "{ENTER}",
        "\t": "{TAB}",
    }
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    escaped_text = "".join(special_chars.get(ch, ch) for ch in normalized)

    # Inside a PowerShell single-quoted string ('...'), backticks are literal (NOT escape chars).
    # Only single quotes (and Unicode single-quote delimiters) must be doubled.
    ps_escaped = (
        escaped_text
        .replace("'", "''")
        .replace("\u2018", "\u2018\u2018")
        .replace("\u2019", "\u2019\u2019")
        .replace("\u201a", "\u201a\u201a")
        .replace("\u201b", "\u201b\u201b")
    )
    ps_cmd = f"Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.SendKeys]::SendWait('{ps_escaped}')"

    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            timeout=10,
            check=True,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return f"Typed: '{text}'"
    except Exception as e:
        return f"Error typing text: {e}"


def gui_hotkey(keys: List[str]) -> str:
    """
    Trigger a keyboard shortcut combination (e.g. ['ctrl', 's'] to save, ['alt', 'tab'] to switch app).
    
    Args:
        keys: List of key names (e.g. ['ctrl', 'shift', 'esc'], ['win', 'd']).
    """
    if not keys:
        return "Please specify keys for the hotkey combination."

    if sys.platform != "win32":
        xdotool = shutil.which("xdotool")
        if not xdotool:
            return "GUI hotkeys on Linux requires 'xdotool'. Install with: sudo apt install xdotool"
        mapped = []
        for k in keys:
            clean_k = k.lower().strip()
            if clean_k in _XDOTOOL_KEY_MAP:
                mapped.append(_XDOTOOL_KEY_MAP[clean_k])
            elif clean_k:
                mapped.append(clean_k)
        combo = "+".join(mapped)
        try:
            subprocess.run(
                [xdotool, "key", "--clearmodifiers", combo],
                timeout=5,
                check=True,
                capture_output=True,
                shell=False,
            )
            return f"Triggered hotkey shortcut: {'+'.join(keys)}."
        except Exception as e:
            return f"Error triggering hotkey via xdotool: {e}"

    user32 = ctypes.windll.user32
    key_codes = []
    for k in keys:
        clean_k = k.lower().strip()
        if clean_k in VK_MAP:
            key_codes.append(VK_MAP[clean_k])
        elif len(clean_k) == 1:
            # Alpha-numeric ASCII virtual key code
            key_codes.append(ord(clean_k.upper()))

    # Press down in order
    for vk in key_codes:
        user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)

    # Release in reverse order
    for vk in reversed(key_codes):
        user32.keybd_event(vk, 0, 2, 0)

    joined = "+".join(keys)
    return f"Triggered hotkey shortcut: {joined}."


def set_workspace_mode(mode: str) -> str:
    """
    Switch entire desktop environment and hardware to a preset workspace mode.
    
    Args:
        mode: 'coding', 'focus', or 'gaming'.
    """
    m = mode.lower().strip()
    from tools.system_tools import open_application, set_volume
    from tools.windows_tools import set_brightness

    if m in ("coding", "code", "dev"):
        open_application("vs code")
        open_application("brave")
        set_volume(40)
        return "Coding mode activated: Opened VS Code and Brave, volume set to 40%."

    elif m in ("focus", "study", "work"):
        set_volume(20)
        try:
            set_brightness(40)
        except Exception:
            pass
        return "Focus mode activated: Sound dimmed, screen brightness adjusted."

    elif m in ("gaming", "game"):
        # Optimize power plan for maximum CPU performance
        try:
            if sys.platform == "win32":
                # High performance power scheme GUID
                subprocess.run(
                    ["powercfg", "/setactive", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"],
                    capture_output=True,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                ppctl = shutil.which("powerprofilesctl")
                if ppctl:
                    subprocess.run([ppctl, "set", "performance"], capture_output=True, shell=False)
        except Exception:
            pass
        set_volume(60)
        return "Gaming mode activated: High performance power plan engaged, volume set to 60%."

    return f"Unknown workspace mode '{mode}'. Available modes are: coding, focus, gaming."
