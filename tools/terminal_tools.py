"""
Terminal execution tool for Yum V5 — Smart Agent.
Enforces tools.safety path/command checks and mandatory UI confirmation before execution.
"""

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional, Tuple

from config import PROJECT_ROOT, PROJECTS
from tools.audit import audit_tool_event
from tools.dispatcher import require_confirmation
from tools.safety import check_command_safety, validate_path_access

DEFAULT_TIMEOUT_SECONDS = 45
MAX_OUTPUT_CHARS = 4000


def _resolve_working_directory(cwd: Optional[str]) -> Tuple[Optional[Path], Optional[str]]:
    """Resolve and validate working directory against tools.safety approved roots."""
    if not cwd or cwd.strip() in ("", ".", "default", "workspace"):
        candidate = PROJECT_ROOT.resolve()
    else:
        c_lower = cwd.strip().lower()
        candidate = None
        for proj_name, proj_path in PROJECTS.items():
            if proj_name.lower() == c_lower or proj_name.lower() in c_lower or c_lower in proj_name.lower():
                candidate = Path(proj_path).resolve()
                break
        if candidate is None:
            p = Path(cwd.strip()).expanduser().resolve()
            if not p.exists() or not p.is_dir():
                return None, f"Error: Working directory '{cwd}' does not exist."
            candidate = p

    err = validate_path_access(candidate, for_write=True, require_approved_root=True)
    if err:
        return None, err
    return candidate, None


def run_terminal_command(
    command: str,
    cwd: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> str:
    """
    Execute a terminal command (PowerShell) within an approved workspace directory.
    Enforces tools.safety checks and requires explicit UI confirmation before running.
    """
    cmd = (command or "").strip()
    if not cmd:
        return "Error: No command specified."

    # 1. Enforce tools.safety command & protected-path checks
    safety_err = check_command_safety(cmd)
    if safety_err:
        audit_tool_event(
            "run_terminal_command",
            {"command": cmd, "reason": safety_err},
            "blocked",
        )
        return safety_err

    # 2. Validate working directory against approved workspace roots & protected paths
    work_dir, dir_err = _resolve_working_directory(cwd)
    if dir_err or work_dir is None:
        audit_tool_event(
            "run_terminal_command",
            {"command": cmd, "cwd": cwd, "reason": dir_err},
            "blocked",
        )
        return dir_err or "Error: Invalid working directory."

    # 3. Require explicit user confirmation via desktop UI bridge (fails closed if no UI/denied)
    approved, deny_msg = require_confirmation(
        "run_terminal_command",
        f"Run terminal command in {work_dir}?\n{cmd}",
    )
    if not approved:
        return deny_msg

    timeout = max(5, min(120, int(timeout or DEFAULT_TIMEOUT_SECONDS)))
    if sys.platform == "win32":
        shell_cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd]
        run_kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    else:
        shell_bin = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
        shell_cmd = [shell_bin, "-c", cmd]
        run_kwargs = {}

    audit_tool_event(
        "run_terminal_command",
        {"command": cmd, "cwd": str(work_dir)},
        "executing",
    )

    try:
        proc = subprocess.run(
            shell_cmd,
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            **run_kwargs,
        )

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        exit_code = proc.returncode

        def truncate(text: str) -> str:
            if len(text) <= MAX_OUTPUT_CHARS:
                return text
            half = MAX_OUTPUT_CHARS // 2
            return f"{text[:half]}\n... [truncated {len(text) - MAX_OUTPUT_CHARS} characters] ...\n{text[-half:]}"

        result_parts = [f"Command: {cmd}", f"Directory: {work_dir}", f"Exit Code: {exit_code}"]
        if stdout:
            result_parts.append(f"Output:\n{truncate(stdout)}")
        if stderr:
            result_parts.append(f"Errors:\n{truncate(stderr)}")
        if not stdout and not stderr:
            result_parts.append("Result: (Command completed with no output)")

        final_result = "\n".join(result_parts)
        audit_tool_event(
            "run_terminal_command",
            {"command": cmd, "exit_code": exit_code},
            "completed" if exit_code == 0 else "failed",
        )
        return final_result

    except subprocess.TimeoutExpired:
        audit_tool_event("run_terminal_command", {"command": cmd, "timeout": timeout}, "timeout")
        return f"Command timed out after {timeout} seconds: '{cmd}'"
    except Exception as e:
        audit_tool_event("run_terminal_command", {"command": cmd, "error": str(e)}, "error")
        return f"Execution error running '{cmd}': {e}"
