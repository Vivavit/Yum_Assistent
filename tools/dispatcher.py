"""
Centralized tool execution dispatcher for Yum.
Enforces tools.safety path/command checks and real UI confirmation (via server.bridge)
for every destructive or privileged tool invocation.
"""

from __future__ import annotations

import functools
from pathlib import Path
import threading
from typing import Any, Callable, Dict, Optional, Tuple

from config import CONFIRMATION_TIMEOUT_SECONDS
from tools.audit import audit_tool_event
from tools.safety import check_command_safety, is_protected_path

CONFIRMATION_REQUIRED_TOOLS = frozenset({
    "run_terminal_command",
    "install_software",
    "update_all_software",
    "empty_recycle_bin",
    "clean_temp_files",
    "kill_frozen_processes",
    "sleep_pc",
    "lock_pc",
    "git_commit",
    "organize_folder",
    "run_project",
})

_WRITE_PATH_ARG_KEYS = frozenset({
    "relative_path",
    "file_path",
    "folder_target",
    "cwd",
})

_READ_PATH_ARG_KEYS = frozenset({
    "relative_path",
    "file_path",
    "subfolder",
})

_WRITE_TOOLS = frozenset({
    "create_project_file",
    "write_project_file",
    "create_project_folder",
    "create_new_project",
    "append_project_note",
    "obsidian_create_note",
    "obsidian_append_daily",
    "organize_folder",
    "run_terminal_command",
    "git_commit",
    "git_branch",
    "run_project",
})

_local_state = threading.local()
_confirmation_lock = threading.Lock()
_active_confirm_slot: Optional[Dict[str, Any]] = None


def _is_confirmed_in_frame(tool_name: str) -> bool:
    confirmed = getattr(_local_state, "confirmed_tools", None)
    return bool(confirmed and tool_name in confirmed)


def resolve_pending_confirmation(approved: bool) -> bool:
    """
    Deliver a UI Allow/Deny response to a waiting synchronous confirmation call.
    Returns True if a pending dispatcher confirmation consumed the response.
    """
    with _confirmation_lock:
        slot = _active_confirm_slot
    if slot is None:
        return False
    slot["approved"] = bool(approved)
    slot["event"].set()
    return True


def _format_confirmation_message(tool_name: str, arguments: Dict[str, Any]) -> str:
    """Build a clear, concise confirmation prompt for the desktop UI banner."""
    if tool_name == "run_terminal_command":
        cmd = str(arguments.get("command", "")).strip()
        cwd = arguments.get("cwd")
        loc = f" in {cwd}" if cwd else ""
        return f"Run terminal command{loc}?\n{cmd}"
    if tool_name == "install_software":
        return f"Install software via winget: {arguments.get('app_name', '')}?"
    if tool_name == "update_all_software":
        return "Upgrade all installed Windows applications via winget?"
    if tool_name == "empty_recycle_bin":
        return "Permanently empty the Windows Recycle Bin?"
    if tool_name == "clean_temp_files":
        return "Delete temporary files from the Windows Temp directory?"
    if tool_name == "kill_frozen_processes":
        return "Force-terminate unresponsive Windows processes?"
    if tool_name == "sleep_pc":
        return "Put this PC to sleep?"
    if tool_name == "lock_pc":
        return "Lock this Windows workstation?"
    if tool_name == "git_commit":
        msg = str(arguments.get("message", "")).strip()
        repo = arguments.get("project_name") or "current repository"
        return f"Commit changes in {repo} with message:\n{msg}"
    if tool_name == "organize_folder":
        target = arguments.get("folder_target", "downloads")
        return f"Move and organize files in folder '{target}'?"
    if tool_name == "close_tab":
        return f"Close browser tab #{arguments.get('index', '')}?"
    if tool_name == "run_project":
        return f"Run project '{arguments.get('project', '')}'?"
    return f"Allow privileged action '{tool_name}'?"


def validate_tool_arguments(tool_name: str, arguments: Dict[str, Any]) -> Optional[str]:
    """Enforce tools.safety checks centrally across tool arguments before execution."""
    if not isinstance(arguments, dict):
        return None

    if tool_name == "run_terminal_command":
        cmd_err = check_command_safety(str(arguments.get("command", "")))
        if cmd_err:
            return cmd_err

    for_write = tool_name in _WRITE_TOOLS
    keys_to_check = _WRITE_PATH_ARG_KEYS if for_write else _READ_PATH_ARG_KEYS
    for key in keys_to_check:
        val = arguments.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        cleaned = val.strip()
        if any(sep in cleaned for sep in ("\\", "/", ":")) or cleaned.startswith("."):
            try:
                p = Path(cleaned).expanduser()
                if is_protected_path(p, for_write=for_write):
                    return f"Access blocked: '{cleaned}' is a protected path."
            except Exception:
                pass
    return None


def require_confirmation(
    tool_name: str,
    description: str,
    timeout_seconds: float = CONFIRMATION_TIMEOUT_SECONDS,
) -> Tuple[bool, str]:
    """
    Request explicit user approval via the Electron desktop UI bridge.
    Fails closed when no UI client is connected, on denial, or on timeout.
    """
    if _is_confirmed_in_frame(tool_name):
        return True, ""

    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
    except Exception as exc:
        msg = f"Action '{tool_name}' blocked: confirmation bridge unavailable ({exc})."
        audit_tool_event(tool_name, {"confirmation": "bridge_unavailable"}, msg)
        return False, msg

    if bridge is None or not getattr(bridge, "running", True) or not getattr(bridge, "clients", True):
        msg = (
            f"Action '{tool_name}' requires user confirmation in the desktop UI, "
            "but no UI client is connected. Action cancelled."
        )
        audit_tool_event(tool_name, {"confirmation": "no_ui_client"}, msg)
        return False, msg

    global _active_confirm_slot
    slot: Dict[str, Any] = {"event": threading.Event(), "approved": None}
    with _confirmation_lock:
        _active_confirm_slot = slot

    try:
        try:
            bridge.emit_confirmation_request(description, timeout_seconds=timeout_seconds)
        except TypeError:
            bridge.emit_confirmation_request(description)

        if slot["event"].is_set():
            approved = slot["approved"]
        else:
            try:
                approved = bridge.wait_for_confirmation(timeout_seconds=timeout_seconds)
            except TypeError:
                approved = bridge.wait_for_confirmation()
            if approved is None and slot["event"].is_set():
                approved = slot["approved"]
    except Exception as exc:
        msg = f"Action '{tool_name}' cancelled: confirmation error ({exc})."
        audit_tool_event(tool_name, {"confirmation": "error"}, msg)
        return False, msg
    finally:
        with _confirmation_lock:
            if _active_confirm_slot is slot:
                _active_confirm_slot = None

    if approved is True:
        audit_tool_event(tool_name, {"confirmation": "approved"}, "confirmed")
        return True, ""

    if approved is False:
        msg = f"Action '{tool_name}' was denied by the user."
        audit_tool_event(tool_name, {"confirmation": "denied"}, msg)
        return False, msg

    try:
        if hasattr(bridge, "emit_state"):
            bridge.emit_state("idle")
    except Exception:
        pass
    msg = f"Confirmation timed out for '{tool_name}', so the action was cancelled."
    audit_tool_event(tool_name, {"confirmation": "timeout"}, msg)
    return False, msg


def _execute_guarded(tool_name: str, handler: Callable[..., Any], arguments: Dict[str, Any]) -> Any:
    """Run centralized safety validation, UI confirmation, and raw handler execution."""
    safety_err = validate_tool_arguments(tool_name, arguments)
    if safety_err:
        audit_tool_event(tool_name, arguments, safety_err)
        return safety_err

    needs_confirm = tool_name in CONFIRMATION_REQUIRED_TOOLS
    if needs_confirm:
        prompt = _format_confirmation_message(tool_name, arguments)
        approved, deny_msg = require_confirmation(tool_name, prompt)
        if not approved:
            return deny_msg

    confirmed_set = getattr(_local_state, "confirmed_tools", None)
    if confirmed_set is None:
        confirmed_set = set()
        _local_state.confirmed_tools = confirmed_set

    added = False
    if needs_confirm and tool_name not in confirmed_set:
        confirmed_set.add(tool_name)
        added = True
    try:
        return handler(**arguments)
    finally:
        if added:
            confirmed_set.discard(tool_name)


def make_guarded_handler(tool_name: str, handler: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a raw tool handler so every call via TOOL_HANDLERS enforces safety & confirmation."""
    @functools.wraps(handler)
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        if args:
            # Map positional args onto parameter names so safety & confirmation messages see them.
            import inspect
            try:
                bound = inspect.signature(handler).bind(*args, **kwargs)
                bound.apply_defaults()
                merged = dict(bound.arguments)
            except TypeError:
                return handler(*args, **kwargs)
            return _execute_guarded(tool_name, handler, merged)
        return _execute_guarded(tool_name, handler, kwargs)

    return _wrapped


def dispatch_tool(
    tool_name: str,
    arguments: Optional[Dict[str, Any]] = None,
    *,
    audit: bool = False,
    **kwargs: Any,
) -> Any:
    """Central entry point to execute any registered tool with safety, confirmation, and optional audit."""
    from tools.registry import RAW_TOOL_HANDLERS

    handler = RAW_TOOL_HANDLERS.get(tool_name)
    if handler is None:
        msg = f"Unknown tool: '{tool_name}'."
        audit_tool_event(tool_name, arguments or kwargs, msg)
        return msg

    merged: Dict[str, Any] = {}
    if isinstance(arguments, dict):
        merged.update(arguments)
    if kwargs:
        merged.update(kwargs)

    result = _execute_guarded(tool_name, handler, merged)
    if audit:
        audit_tool_event(tool_name, merged, result)
    return result
