"""
Software and Package Management Tool for Yum via Windows Package Manager (winget).
Enforces UI confirmation on installs/upgrades and checks winget exit codes accurately.
"""

import shutil
import subprocess
import threading
from typing import Tuple

from tools.audit import audit_tool_event
from tools.dispatcher import require_confirmation

# Common winget non-zero informational exit codes (signed 32-bit int equivalents of 0x8A15xxxx)
_WINGET_NO_UPDATE_AVAILABLE = {-1978335189, 0x8A15002B}
_WINGET_ALREADY_INSTALLED = {-1978335135, 0x8A150061}
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _is_winget_available() -> bool:
    """Check if winget CLI is installed and accessible."""
    return shutil.which("winget") is not None


def _summarize_winget_result(
    returncode: int,
    stdout: str,
    stderr: str,
    action_label: str,
    *,
    is_upgrade: bool = False,
) -> Tuple[bool, str]:
    """Interpret winget exit code and return (succeeded, user_message)."""
    if returncode == 0:
        if is_upgrade:
            return True, "All application updates have finished."
        return True, f"Finished {action_label}."
    if is_upgrade and returncode in _WINGET_NO_UPDATE_AVAILABLE:
        return True, "All installed applications are already up to date."
    if not is_upgrade and returncode in _WINGET_ALREADY_INSTALLED:
        return True, f"{action_label.capitalize()} skipped: already installed."

    detail = (stderr or stdout or "").strip().splitlines()
    reason = detail[-1][:180] if detail else f"exit code {returncode}"
    return False, f"Failed: {action_label} (exit code {returncode}: {reason})."


def search_software(query: str) -> str:
    """
    Search for applications available to install via winget.
    """
    if not _is_winget_available():
        return "Windows Package Manager (winget) is not available on this system."

    clean_q = (query or "").strip().strip("\"'")
    if not clean_q or clean_q.startswith(("-", "/")):
        return "Please specify a valid program name to search for."

    try:
        cmd = ["winget", "search", clean_q, "--accept-source-agreements"]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return f"Software search for '{clean_q}' failed (exit code {res.returncode}): {err[:200] or 'no matches found.'}"

        lines = [l.strip() for l in (res.stdout or "").splitlines() if l.strip()]
        results = [l for l in lines if not l.startswith("-") and not l.startswith("Name ")]
        if not results:
            return f"No applications found matching '{clean_q}'."

        top_matches = results[:6]
        return f"Found applications for '{clean_q}':\n" + "\n".join(top_matches)
    except subprocess.TimeoutExpired:
        return f"Search timed out while looking for '{clean_q}'."
    except Exception as e:
        return f"Error searching for software: {e}"


def _notify_user(message: str) -> None:
    try:
        from audio import speak
        speak(message)
    except Exception:
        pass


def install_software(app_name: str) -> str:
    """
    Install a software application using winget after UI confirmation, checking exit codes.
    """
    if not _is_winget_available():
        return "winget is not available on this system."

    clean_app = (app_name or "").strip().strip("\"'")
    if not clean_app or clean_app.startswith(("-", "/")) or any(tok.startswith(("-", "/")) for tok in clean_app.split()):
        return "Please specify a valid application name to install."

    approved, deny_msg = require_confirmation(
        "install_software",
        f"Install software via winget: {clean_app}?",
    )
    if not approved:
        return deny_msg

    def _run_install() -> None:
        try:
            cmd = [
                "winget",
                "install",
                clean_app,
                "--accept-source-agreements",
                "--accept-package-agreements",
                "--silent",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                shell=False,
                creationflags=_CREATE_NO_WINDOW,
            )
            ok, msg = _summarize_winget_result(
                proc.returncode,
                proc.stdout or "",
                proc.stderr or "",
                f"installing {clean_app}",
                is_upgrade=False,
            )
            audit_tool_event(
                "install_software",
                {"app_name": clean_app, "exit_code": proc.returncode},
                "completed" if ok else msg,
            )
            if not ok:
                print(f"[WINGET] {msg}")
            _notify_user(msg)
        except Exception as err:
            err_msg = f"Installation error for {clean_app}: {err}"
            audit_tool_event("install_software", {"app_name": clean_app}, err_msg)
            print(f"[WINGET] {err_msg}")
            _notify_user(f"Failed to install {clean_app}.")

    worker = threading.Thread(target=_run_install, daemon=True, name=f"Install-{clean_app}")
    worker.start()

    return f"Starting background installation of '{clean_app}'. I'll notify you with the result when it finishes."


def update_all_software() -> str:
    """
    Upgrade all installed Windows applications via winget after UI confirmation, checking exit codes.
    """
    if not _is_winget_available():
        return "winget is not available on this system."

    approved, deny_msg = require_confirmation(
        "update_all_software",
        "Upgrade all installed Windows applications via winget?",
    )
    if not approved:
        return deny_msg

    def _run_upgrade() -> None:
        try:
            cmd = [
                "winget",
                "upgrade",
                "--all",
                "--include-unknown",
                "--accept-source-agreements",
                "--accept-package-agreements",
                "--silent",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,
                shell=False,
                creationflags=_CREATE_NO_WINDOW,
            )
            ok, msg = _summarize_winget_result(
                proc.returncode,
                proc.stdout or "",
                proc.stderr or "",
                "updating applications",
                is_upgrade=True,
            )
            audit_tool_event(
                "update_all_software",
                {"exit_code": proc.returncode},
                "completed" if ok else msg,
            )
            if not ok:
                print(f"[WINGET] {msg}")
            _notify_user(msg)
        except Exception as err:
            err_msg = f"Upgrade error: {err}"
            audit_tool_event("update_all_software", {}, err_msg)
            print(f"[WINGET] {err_msg}")
            _notify_user("Failed to update installed applications.")

    worker = threading.Thread(target=_run_upgrade, daemon=True, name="WingetUpgradeAll")
    worker.start()

    return "Started updating all installed applications in the background."
