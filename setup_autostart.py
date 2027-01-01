"""
Cross-platform Startup Manager for Yum AI Companion.
- Windows: manages a `.lnk` shortcut in the user's Startup folder.
- Linux: manages an XDG Autostart `.desktop` entry at
  `~/.config/autostart/yum-assistant.desktop` (respecting `XDG_CONFIG_HOME`).
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent
STARTUP_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
SHORTCUT_PATH = STARTUP_DIR / "Yum Assistant.lnk"
LINUX_DESKTOP_FILENAME = "yum-assistant.desktop"


def get_linux_autostart_path() -> Path:
    """Return the XDG autostart .desktop path on Linux (respecting XDG_CONFIG_HOME)."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
    config_root = Path(xdg_config).expanduser() if xdg_config else (Path.home() / ".config")
    return config_root / "autostart" / LINUX_DESKTOP_FILENAME


def get_autostart_path() -> Path:
    """Return the platform-appropriate autostart entry path."""
    if sys.platform.startswith("linux"):
        return get_linux_autostart_path()
    return SHORTCUT_PATH


def _find_linux_launcher(project_root: Path) -> Path:
    """Find the best Linux launcher (prefers AppImage, unpacked binary, or launch_desktop.sh)."""
    dist_dir = project_root / "desktop" / "dist"
    candidates = []

    if dist_dir.is_dir():
        # Prefer packaged AppImage first
        appimages = sorted(dist_dir.glob("*.AppImage"))
        candidates.extend(appimages)
        for binary_name in ("Yum", "yum", "yum-ai-companion", "Yum AI Companion"):
            candidates.append(dist_dir / "linux-unpacked" / binary_name)

    # Also check project root for a portable AppImage or binary
    candidates.extend(sorted(project_root.glob("*.AppImage")))
    candidates.append(project_root / "launch_desktop.sh")

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return project_root / "launch_desktop.sh"


def get_launcher_path(project_root: Optional[Path] = None) -> Path:
    """Find the best executable or script to launch Yum for the current OS."""
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    if sys.platform.startswith("linux"):
        return _find_linux_launcher(root)

    candidates = [
        root / "desktop" / "dist" / "win-unpacked" / "Yum.exe",
        root / "Yum.exe",
        root / "desktop" / "dist" / "Yum.exe",
        root / "launch_desktop.bat",
    ]
    for c in candidates:
        if c.exists():
            return c
    return root / "launch_desktop.bat"


def is_autostart_enabled() -> bool:
    """Check if Yum auto-start is currently enabled for the active OS."""
    if sys.platform.startswith("linux"):
        return get_linux_autostart_path().is_file()
    if sys.platform == "win32":
        return SHORTCUT_PATH.exists()
    return False


def _enable_linux_autostart() -> bool:
    """Create an XDG Autostart .desktop entry for Linux."""
    launcher = get_launcher_path()
    if not launcher.is_file():
        print(f"Error: Launcher not found at {launcher}")
        return False

    desktop_file = get_linux_autostart_path()
    desktop_file.parent.mkdir(parents=True, exist_ok=True)

    launcher_str = str(launcher)
    if launcher.suffix.lower() == ".sh":
        exec_cmd = f'/usr/bin/env bash "{launcher_str}"'
    else:
        exec_cmd = f'"{launcher_str}"'

    icon_candidates = [
        PROJECT_ROOT / "desktop" / "assets" / "icon.png",
        PROJECT_ROOT / "desktop" / "assets" / "tray-16.png",
    ]
    icon_path = next((str(p) for p in icon_candidates if p.is_file()), "")

    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=Yum AI Companion",
        "Comment=Local-first AI desktop companion",
        f"Exec={exec_cmd}",
        f"Path={PROJECT_ROOT}",
    ]
    if icon_path:
        lines.append(f"Icon={icon_path}")
    lines.extend([
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
    ])

    try:
        desktop_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Auto-start enabled! Target: {launcher.name} -> Entry: {desktop_file}")
        return True
    except OSError as err:
        print(f"Failed to enable Linux auto-start: {err}")
        return False


def _disable_linux_autostart() -> bool:
    """Remove the Linux XDG Autostart .desktop entry."""
    desktop_file = get_linux_autostart_path()
    try:
        if desktop_file.is_file():
            desktop_file.unlink()
            print("Auto-start disabled! XDG autostart entry removed.")
        else:
            print("Auto-start is already disabled.")
        return True
    except OSError as err:
        print(f"Failed to disable Linux auto-start: {err}")
        return False


def _enable_windows_autostart() -> bool:
    """Create a Windows shortcut in the user's Startup folder."""
    launcher = get_launcher_path()
    if not launcher.exists():
        print(f"Error: Launcher not found at {launcher}")
        return False

    STARTUP_DIR.mkdir(parents=True, exist_ok=True)

    # Use Normal window (1) for native GUI exe, or Minimized (7) for console bat
    window_style = 1 if launcher.suffix.lower() == ".exe" else 7

    # Static PowerShell script; all paths are passed via environment variables (never interpolated)
    ps_script = """
    $WshShell = New-Object -comObject WScript.Shell;
    $Shortcut = $WshShell.CreateShortcut($env:YUM_SHORTCUT_PATH);
    $Shortcut.TargetPath = $env:YUM_LAUNCHER;
    $Shortcut.WorkingDirectory = $env:YUM_PROJECT_ROOT;
    $Shortcut.WindowStyle = [int]$env:YUM_WINDOW_STYLE;
    $Shortcut.Description = 'Yum Voice AI Companion';
    $IconPath = $env:YUM_ICON_PATH;
    if (Test-Path -LiteralPath $IconPath) {
        $Shortcut.IconLocation = $IconPath;
    }
    $Shortcut.Save();
    """
    env = dict(os.environ)
    env.update({
        "YUM_SHORTCUT_PATH": str(SHORTCUT_PATH),
        "YUM_LAUNCHER": str(launcher),
        "YUM_PROJECT_ROOT": str(PROJECT_ROOT),
        "YUM_WINDOW_STYLE": str(window_style),
        "YUM_ICON_PATH": str(PROJECT_ROOT / "desktop" / "assets" / "icon.ico"),
    })

    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            check=True,
            capture_output=True,
            text=True,
            env=env,
            shell=False,
        )
        print(f"Auto-start enabled! Target: {launcher.name} -> Shortcut: {SHORTCUT_PATH}")
        return True
    except subprocess.CalledProcessError as err:
        print(f"Failed to enable auto-start: {err.stderr}")
        return False


def _disable_windows_autostart() -> bool:
    """Remove the Windows startup shortcut."""
    try:
        if SHORTCUT_PATH.exists():
            SHORTCUT_PATH.unlink()
            print("Auto-start disabled! Shortcut removed.")
        else:
            print("Auto-start is already disabled.")
        return True
    except Exception as err:
        print(f"Failed to disable auto-start: {err}")
        return False


def enable_autostart() -> bool:
    """Enable starting Yum automatically on OS sign-in."""
    if sys.platform.startswith("linux"):
        return _enable_linux_autostart()
    if sys.platform == "win32":
        return _enable_windows_autostart()
    print(f"Auto-start is not supported on platform: {sys.platform}")
    return False


def disable_autostart() -> bool:
    """Disable starting Yum automatically on OS sign-in."""
    if sys.platform.startswith("linux"):
        return _disable_linux_autostart()
    if sys.platform == "win32":
        return _disable_windows_autostart()
    return True


if __name__ == "__main__":
    action = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if action == "enable":
        enable_autostart()
    elif action == "disable":
        disable_autostart()
    elif action == "toggle":
        if is_autostart_enabled():
            disable_autostart()
        else:
            enable_autostart()
    else:
        status = "ENABLED" if is_autostart_enabled() else "DISABLED"
        os_label = "Linux" if sys.platform.startswith("linux") else "Windows"
        print(f"Yum {os_label} Auto-Start: {status}")
        print(f"Autostart Path: {get_autostart_path()}")
        print("Usage: python setup_autostart.py [enable|disable|toggle|status]")
