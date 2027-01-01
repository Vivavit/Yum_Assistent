"""
Cross-platform System, Hardware, Media, and Maintenance Automation Engine for Yum.
Uses native Win32 APIs / PowerShell on Windows and native CLI / psutil fallbacks on Linux.
"""

import ctypes
import os
import shutil
import string
import subprocess
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

import psutil

# Win32 Virtual Key Codes
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

# Shell Recycle Bin Flags
SHERB_NOCONFIRMATION = 0x00000001
SHERB_NOPROGRESSUI = 0x00000002
SHERB_NOSOUND = 0x00000004


# Win32 Application Commands for Media
HWND_BROADCAST = 0xFFFF
WM_APPCOMMAND = 0x0319
APPCOMMAND_MEDIA_NEXTTRACK = 11
APPCOMMAND_MEDIA_PREVIOUSTRACK = 12
APPCOMMAND_MEDIA_STOP = 13
APPCOMMAND_MEDIA_PLAY_PAUSE = 14

_LINUX_MEDIA_XDO_KEYS = {
    "play-pause": "XF86AudioPlay",
    "next": "XF86AudioNext",
    "previous": "XF86AudioPrev",
    "stop": "XF86AudioStop",
}

_LINUX_MEDIA_SUCCESS_MSGS = {
    "play-pause": "Toggled media playback.",
    "next": "Skipped to next track.",
    "previous": "Playing previous track.",
    "stop": "Stopped playback.",
}


def _is_windows() -> bool:
    return sys.platform == "win32"


def _creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if _is_windows() else 0


def _send_media_key(vk_code: int) -> None:
    """Simulate a multimedia keypress via Win32 keybd_event with mapped scan code."""
    if not _is_windows():
        raise RuntimeError("Win32 media keys are only available on Windows.")
    user32 = ctypes.windll.user32
    scan = user32.MapVirtualKeyW(vk_code, 0)
    user32.keybd_event(vk_code, scan, KEYEVENTF_EXTENDEDKEY, 0)
    user32.keybd_event(vk_code, scan, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)


def _linux_media_action(action: str) -> str:
    """Control media playback on Linux via playerctl or xdotool."""
    playerctl = shutil.which("playerctl")
    if playerctl:
        try:
            proc = subprocess.run(
                [playerctl, action],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0:
                return _LINUX_MEDIA_SUCCESS_MSGS.get(action, "Media command sent.")
        except Exception:
            pass

    xdotool = shutil.which("xdotool")
    xdo_key = _LINUX_MEDIA_XDO_KEYS.get(action)
    if xdotool and xdo_key:
        try:
            proc = subprocess.run(
                [xdotool, "key", "--clearmodifiers", xdo_key],
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            if proc.returncode == 0:
                return _LINUX_MEDIA_SUCCESS_MSGS.get(action, "Media command sent.")
        except Exception:
            pass

    return (
        "Media control on Linux requires 'playerctl' (or 'xdotool'). "
        "Install with: sudo apt install playerctl"
    )


def _linux_power_action(action: str) -> Optional[str]:
    """Run a systemd power action ('suspend', 'poweroff', 'reboot') on Linux."""
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return None
    proc = subprocess.run(
        [systemctl, action],
        capture_output=True,
        text=True,
        timeout=8,
        shell=False,
    )
    if proc.returncode == 0:
        return f"Initiated system {action}."
    err = (proc.stderr or proc.stdout or "").strip()
    return f"Failed to {action} system: {err or f'exit code {proc.returncode}'}"


def media_play_pause() -> str:
    """Toggle media Play/Pause across YouTube (in browser), Spotify, VLC, and system media."""
    # 1. Try browser Playwright session if active — short-circuit on first toggled video
    try:
        from browser_manager import get_browser_manager
        bm = get_browser_manager()
        if bm and bm.is_initialized() and bm._context:
            for page in bm._context.pages:
                try:
                    res = page.evaluate("""() => {
                        const v = document.querySelector('video');
                        if (!v) return null;
                        if (v.paused) { v.play(); return 'resumed'; }
                        else { v.pause(); return 'paused'; }
                    }""")
                    if res:
                        return f"{str(res).capitalize()} video playback in browser."
                except Exception:
                    continue
    except Exception:
        pass

    # 2. If active foreground window is specifically YouTube, send 'k' and short-circuit
    try:
        from tools.win32_utils import get_foreground_window_info
        win_info = get_foreground_window_info()
        title_lower = (win_info.get("title") or "").lower() if win_info else ""
        if "youtube" in title_lower:
            if _is_windows():
                user32 = ctypes.windll.user32
                user32.keybd_event(0x4B, 0, 0, 0)
                user32.keybd_event(0x4B, 0, KEYEVENTF_KEYUP, 0)
                return "Toggled YouTube playback."
            xdotool = shutil.which("xdotool")
            if xdotool:
                proc = subprocess.run(
                    [xdotool, "key", "--clearmodifiers", "k"],
                    capture_output=True,
                    timeout=3,
                    shell=False,
                )
                if proc.returncode == 0:
                    return "Toggled YouTube playback."
    except Exception:
        pass

    if not _is_windows():
        return _linux_media_action("play-pause")

    # 3. Dispatch standard Windows media Play/Pause key and short-circuit
    try:
        _send_media_key(VK_MEDIA_PLAY_PAUSE)
        return "Toggled media playback."
    except Exception:
        pass

    # 4. Fallback: broadcast WM_APPCOMMAND only if keybd_event failed
    try:
        ctypes.windll.user32.SendMessageW(
            HWND_BROADCAST,
            WM_APPCOMMAND,
            0,
            (APPCOMMAND_MEDIA_PLAY_PAUSE << 16),
        )
        return "Toggled media playback."
    except Exception as e:
        return f"Failed to toggle media playback: {e}"


def _click_youtube_nav_button(direction: str) -> bool:
    """Click YouTube's next or previous button in an active Playwright browser tab if present."""
    selector = ".ytp-next-button" if direction == "next" else ".ytp-prev-button"
    try:
        from browser_manager import get_browser_manager
        bm = get_browser_manager()
        if bm and bm.is_initialized() and not bm._is_direct_browser and bm._context:
            for page in bm._context.pages:
                try:
                    url_lower = (page.url or "").lower()
                    if "youtube.com" not in url_lower:
                        continue
                    clicked = page.evaluate(f"""() => {{
                        const btn = document.querySelector('{selector}');
                        if (!btn) return false;
                        const style = window.getComputedStyle(btn);
                        if (style.display === 'none' || style.visibility === 'hidden') return false;
                        btn.click();
                        return true;
                    }}""")
                    if clicked:
                        return True
                except Exception:
                    continue
    except Exception:
        pass
    return False


def _send_youtube_shift_key(vk_code: int, xdo_combo: str) -> bool:
    """If the foreground window is YouTube, send Shift+N (next) or Shift+P (previous)."""
    try:
        from tools.win32_utils import get_foreground_window_info
        win_info = get_foreground_window_info()
        title_lower = (win_info.get("title") or "").lower() if win_info else ""
        if "youtube" not in title_lower:
            return False
        if _is_windows():
            user32 = ctypes.windll.user32
            VK_SHIFT = 0x10
            user32.keybd_event(VK_SHIFT, 0, 0, 0)
            user32.keybd_event(vk_code, 0, 0, 0)
            user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
            return True
        xdotool = shutil.which("xdotool")
        if xdotool:
            proc = subprocess.run(
                [xdotool, "key", "--clearmodifiers", xdo_combo],
                capture_output=True,
                timeout=3,
                shell=False,
            )
            return proc.returncode == 0
    except Exception:
        pass
    return False


def media_next_track() -> str:
    """Skip to the next track/song across YouTube (browser), Spotify, VLC, and system media."""
    if _click_youtube_nav_button("next"):
        return "Skipped to next track in browser."

    if _send_youtube_shift_key(0x4E, "shift+n"):
        return "Skipped to next track on YouTube."

    if not _is_windows():
        return _linux_media_action("next")

    try:
        _send_media_key(VK_MEDIA_NEXT_TRACK)
        return "Skipped to next track."
    except Exception:
        pass

    try:
        ctypes.windll.user32.SendMessageW(
            HWND_BROADCAST,
            WM_APPCOMMAND,
            0,
            (APPCOMMAND_MEDIA_NEXTTRACK << 16),
        )
        return "Skipped to next track."
    except Exception as e:
        return f"Failed to skip track: {e}"


def media_previous_track() -> str:
    """Replay or go back to the previous track across YouTube, Spotify, VLC, and system media."""
    if _click_youtube_nav_button("previous"):
        return "Playing previous track in browser."

    if _send_youtube_shift_key(0x50, "shift+p"):
        return "Playing previous track on YouTube."

    if not _is_windows():
        return _linux_media_action("previous")

    try:
        _send_media_key(VK_MEDIA_PREV_TRACK)
        return "Playing previous track."
    except Exception:
        pass

    try:
        ctypes.windll.user32.SendMessageW(
            HWND_BROADCAST,
            WM_APPCOMMAND,
            0,
            (APPCOMMAND_MEDIA_PREVIOUSTRACK << 16),
        )
        return "Playing previous track."
    except Exception as e:
        return f"Failed to go to previous track: {e}"


def media_stop() -> str:
    """Stop media playback."""
    if not _is_windows():
        return _linux_media_action("stop")
    try:
        _send_media_key(VK_MEDIA_STOP)
        return "Stopped playback."
    except Exception as e:
        return f"Failed to stop playback: {e}"


def lock_pc() -> str:
    """Lock the workstation (requires UI confirmation)."""
    from tools.dispatcher import require_confirmation
    approved, deny_msg = require_confirmation("lock_pc", "Lock this workstation?")
    if not approved:
        return deny_msg

    if not _is_windows():
        candidates = [
            ("loginctl", ["lock-session"]),
            ("xdg-screensaver", ["lock"]),
            ("gnome-screensaver-command", ["-l"]),
        ]
        for binary, args in candidates:
            exe = shutil.which(binary)
            if not exe:
                continue
            try:
                proc = subprocess.run(
                    [exe, *args],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    shell=False,
                )
                if proc.returncode == 0:
                    return "PC is now locked. See you soon."
            except Exception:
                continue
        return "Could not lock the session on Linux (tried loginctl and xdg-screensaver)."

    try:
        success = ctypes.windll.user32.LockWorkStation()
        if success:
            return "PC is now locked. See you soon."
        return "Failed to lock workstation."
    except Exception as e:
        return f"Error locking PC: {e}"


def sleep_pc() -> str:
    """Suspend computer into low-power sleep mode."""
    from tools.dispatcher import require_confirmation
    approved, deny_msg = require_confirmation("sleep_pc", "Put this PC to sleep?")
    if not approved:
        return deny_msg

    if not _is_windows():
        try:
            res = _linux_power_action("suspend")
            if res is None:
                return "Failed to initiate sleep: 'systemctl' is not available on this Linux system."
            if res.startswith("Initiated"):
                return "Putting the PC to sleep now."
            return res
        except Exception as e:
            return f"Failed to initiate sleep: {e}"

    try:
        powrprof = ctypes.windll.powrprof
        powrprof.SetSuspendState.argtypes = [ctypes.c_bool, ctypes.c_bool, ctypes.c_bool]
        powrprof.SetSuspendState.restype = ctypes.c_bool
        if powrprof.SetSuspendState(False, False, False):
            return "Putting the PC to sleep now."
        return "Failed to initiate sleep (SetSuspendState returned False)."
    except Exception as e:
        return f"Failed to initiate sleep: {e}"


def get_brightness() -> str:
    """Query current monitor brightness percentage (1-100%)."""
    if not _is_windows():
        brightnessctl = shutil.which("brightnessctl")
        if brightnessctl:
            try:
                out = subprocess.check_output(
                    [brightnessctl, "-m"],
                    text=True,
                    timeout=5,
                    shell=False,
                ).strip()
                parts = out.splitlines()[0].split(",") if out else []
                if len(parts) >= 4 and parts[3].endswith("%"):
                    return f"Current screen brightness is {parts[3]}."
            except Exception:
                pass

        # Fallback: inspect Linux sysfs backlight interface
        backlight_root = Path("/sys/class/backlight")
        if backlight_root.is_dir():
            for device_dir in backlight_root.iterdir():
                try:
                    cur = int((device_dir / "brightness").read_text(encoding="utf-8").strip())
                    mx = int((device_dir / "max_brightness").read_text(encoding="utf-8").strip())
                    if mx > 0:
                        pct = round((cur / mx) * 100)
                        return f"Current screen brightness is {pct}%."
                except Exception:
                    continue

        return (
            "Unable to read screen brightness on Linux. "
            "Install 'brightnessctl' (e.g. sudo apt install brightnessctl) on supported displays."
        )

    try:
        cmd = "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -ExpandProperty CurrentBrightness"
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", cmd],
            text=True,
            timeout=5,
            creationflags=_creation_flags(),
        ).strip()
        if out.isdigit():
            return f"Current screen brightness is {out}%."
        return f"Brightness: {out}%."
    except Exception as e:
        return f"Unable to read screen brightness (WMI not supported on external desktop monitors): {e}"


def set_brightness(level: int) -> str:
    """
    Set screen brightness percentage (1-100%).
    
    Args:
        level: Target brightness integer from 1 to 100.
    """
    clamped = max(1, min(100, int(level)))

    if not _is_windows():
        brightnessctl = shutil.which("brightnessctl")
        if not brightnessctl:
            return (
                "Screen brightness control on Linux requires 'brightnessctl'. "
                "Install with: sudo apt install brightnessctl"
            )
        try:
            subprocess.run(
                [brightnessctl, "set", f"{clamped}%"],
                timeout=5,
                check=True,
                capture_output=True,
                shell=False,
            )
            return f"Set screen brightness to {clamped}%."
        except Exception as e:
            return f"Screen brightness control failed via brightnessctl: {e}"

    try:
        cmd = f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1, {clamped})"
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            timeout=5,
            check=True,
            capture_output=True,
            creationflags=_creation_flags(),
        )
        return f"Set screen brightness to {clamped}%."
    except Exception:
        # Fallback using general WMI
        try:
            cmd2 = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {clamped})"
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd2],
                timeout=5,
                check=True,
                capture_output=True,
                creationflags=_creation_flags(),
            )
            return f"Set screen brightness to {clamped}%."
        except Exception as e:
            return f"Screen brightness control is only available on laptops or supported displays: {e}"


def _get_linux_trash_dir() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data).expanduser() if xdg_data else (Path.home() / ".local" / "share")
    return base / "Trash"


def empty_recycle_bin() -> str:
    """Permanently empty the Recycle Bin / Linux Trash (requires UI confirmation)."""
    from tools.dispatcher import require_confirmation
    prompt = (
        "Permanently empty the Windows Recycle Bin?"
        if _is_windows()
        else "Permanently empty the Linux Trash (~/.local/share/Trash)?"
    )
    approved, deny_msg = require_confirmation("empty_recycle_bin", prompt)
    if not approved:
        return deny_msg

    if not _is_windows():
        trash_dir = _get_linux_trash_dir()
        if not trash_dir.exists():
            return "Trash is already empty."
        removed = 0
        for subdir_name in ("files", "info", "expunged"):
            sub = trash_dir / subdir_name
            if not sub.is_dir():
                continue
            for item in sub.iterdir():
                try:
                    if item.is_dir() and not item.is_symlink():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
                    removed += 1
                except Exception:
                    continue
        if removed == 0:
            return "Trash is already empty."
        return f"Trash has been emptied ({removed} item(s) removed)."

    try:
        flags = SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
        hr = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)
        if hr == 0:
            return "Windows Recycle Bin has been emptied."
    except Exception:
        pass

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Clear-RecycleBin -Force -ErrorAction SilentlyContinue"],
            timeout=10,
            capture_output=True,
            shell=False,
            creationflags=_creation_flags(),
        )
        if proc.returncode == 0:
            return "Windows Recycle Bin has been emptied."
        return f"Failed to empty Recycle Bin (exit code {proc.returncode})."
    except Exception as e:
        return f"Failed to empty Recycle Bin: {e}"


def clean_temp_files() -> str:
    """
    Safely remove temporary junk files from the user Temp directory (requires UI confirmation).
    """
    from tools.dispatcher import require_confirmation
    prompt = (
        "Delete temporary files from the Windows Temp directory?"
        if _is_windows()
        else "Delete your temporary files from /tmp?"
    )
    approved, deny_msg = require_confirmation("clean_temp_files", prompt)
    if not approved:
        return deny_msg

    if _is_windows():
        temp_dir = Path(os.environ.get("TEMP", r"C:\Windows\Temp"))
    else:
        temp_dir = Path(os.environ.get("TMPDIR", "/tmp"))

    if not temp_dir.exists():
        return "Temp directory not found."

    current_uid = os.getuid() if hasattr(os, "getuid") else None
    deleted_count = 0
    reclaimed_bytes = 0

    for item in temp_dir.iterdir():
        try:
            if current_uid is not None:
                st = item.lstat()
                if st.st_uid != current_uid:
                    continue
            if item.is_file() or item.is_symlink():
                size = item.stat().st_size if not item.is_symlink() else 0
                item.unlink()
                deleted_count += 1
                reclaimed_bytes += size
            elif item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
                deleted_count += 1
        except Exception:
            # Files currently locked by running processes are skipped safely
            continue

    mb_reclaimed = round(reclaimed_bytes / (1024 * 1024), 2)
    return f"Cleaned up {deleted_count} temporary items ({mb_reclaimed} MB reclaimed)."


def kill_frozen_processes() -> str:
    """
    Find and terminate unresponsive processes (requires UI confirmation).
    """
    from tools.dispatcher import require_confirmation
    approved, deny_msg = require_confirmation(
        "kill_frozen_processes",
        "Force-terminate unresponsive processes?",
    )
    if not approved:
        return deny_msg

    if not _is_windows():
        zombies: List[str] = []
        for proc in psutil.process_iter(["pid", "name", "status"]):
            try:
                if proc.info.get("status") == psutil.STATUS_ZOMBIE:
                    zombies.append(proc.info.get("name") or str(proc.info.get("pid")))
            except (psutil.Error, OSError):
                continue
        if zombies:
            return (
                f"Detected {len(zombies)} defunct/zombie process(es) ({', '.join(zombies[:10])}). "
                "Defunct Linux processes are reaped by their parent process."
            )
        return "All running applications are responsive. No frozen processes found."

    try:
        cmd = 'Get-Process | Where-Object {!$_.Responding} | Select-Object -ExpandProperty ProcessName'
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=8,
            shell=False,
            creationflags=_creation_flags(),
        )
        names = [n.strip() for n in proc.stdout.splitlines() if n.strip()]

        if not names:
            return "All running applications are responsive. No frozen processes found."

        kill_cmd = 'Get-Process | Where-Object {!$_.Responding} | Stop-Process -Force'
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", kill_cmd],
            timeout=10,
            capture_output=True,
            shell=False,
            creationflags=_creation_flags(),
        )
        return f"Terminated {len(names)} frozen process(es): {', '.join(names)}."
    except Exception as e:
        return f"Error scanning for frozen processes: {e}"


def get_fixed_drives() -> List[str]:
    """Return mounted local fixed drive roots (e.g. ['C:\\\\', 'D:\\\\'] on Windows or ['/', '/home'] on Linux)."""
    if not _is_windows():
        ignored_fs = {"squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2", "autofs"}
        mounts: List[str] = []
        seen: set[str] = set()
        try:
            for part in psutil.disk_partitions(all=False):
                if (part.fstype or "").lower() in ignored_fs:
                    continue
                if part.mountpoint.startswith(("/snap/", "/boot/efi", "/run/", "/sys/", "/proc/")):
                    continue
                if part.mountpoint not in seen and os.path.exists(part.mountpoint):
                    seen.add(part.mountpoint)
                    mounts.append(part.mountpoint)
        except Exception:
            pass
        return mounts or ["/"]

    drives: List[str] = []
    kernel32 = getattr(getattr(ctypes, "windll", None), "kernel32", None)
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if not os.path.exists(root):
            continue
        if kernel32 is not None and kernel32.GetDriveTypeW(root) != 3:
            continue
        drives.append(root)
    return drives or ["C:\\"]


def get_disk_space() -> str:
    """
    Check total and free storage space on available fixed drives or mount points.
    """
    reports = []
    is_win = _is_windows()
    for drive in get_fixed_drives():
        try:
            total, used, free = shutil.disk_usage(drive)
            if total <= 0:
                continue
            total_gb = round(total / (1024 ** 3), 1)
            free_gb = round(free / (1024 ** 3), 1)
            used_percent = round((used / total) * 100)
            label = f"Drive {drive[0]}:" if is_win else f"Mount {drive}:"
            reports.append(f"{label} {free_gb} GB free of {total_gb} GB ({used_percent}% used)")
        except Exception:
            pass

    if not reports:
        return "Unable to retrieve disk information."
    return "\n".join(reports)
