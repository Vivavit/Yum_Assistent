"""
Compact path safety & workspace boundary guard for Yum (inspired by Jarvis's safety rules).
Blocks secret/credential/system/startup paths and validates approved workspace roots.
"""

import re
from pathlib import Path
from typing import Iterable, Optional

from config import (
    AUDIT_LOG_PATH,
    OBSIDIAN_VAULT_PATH,
    PROJECT_ROOT,
    PROJECTS,
    YUM_PROJECTS_DIR,
    YUM_WORKSPACE_ROOT,
    YUM_YOUTUBE_DIR,
)

_SECRET_RE = re.compile(
    r"(^|/)("
    r"\.ssh|\.gnupg|\.aws|\.azure|\.kube/config|\.docker/config\.json|"
    r"\.netrc|\.npmrc|\.pypirc|\.git-credentials|\.config/gh|\.config/gcloud|"
    r"\.bridge_token|\.env(\.[\w-]+)?|id_(rsa|ed25519|ecdsa|dsa)(\.pub)?|"
    r"credentials\.json|secrets\.json"
    r")($|/)|"
    r"\.(pem|p12|pfx|key|keystore|jks)$|"
    r"/(Cookies|Login Data|Web Data|logins\.json|key4\.db)(-journal)?$|"
    r"AppData/(Roaming/Microsoft/(Credentials|Protect|Crypto)|Local/Microsoft/Credentials)(/|$)|"
    r"(^|[\s:'\"])/etc/(shadow|gshadow|sudoers)(/|$|\s)",
    re.IGNORECASE,
)

_SYSTEM_WRITE_RE = re.compile(
    r"^[a-z]:/(Windows|Program Files( \(x86\))?|ProgramData)(/|$)|"
    r"(^|[\s'\"])/(etc|boot|usr|bin|sbin|lib|lib64|sys|proc|dev|var/lib|root)(/|$|\s)|"
    r"/Start Menu/Programs/Startup(/|$)|"
    r"/\.config/(autostart|systemd)(/|$)|"
    r"/(Windows)?PowerShell/.*profile\.ps1$|"
    r"(^|/)\.(gitconfig|bashrc|bash_profile|zshrc|profile|zprofile)$",
    re.IGNORECASE,
)

_INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

_HARD_BLOCKED_COMMAND_RE = re.compile(
    r"(?:"
    r"\bformat(?:\.com)?\s+[a-z]:|"
    r"\bdiskpart\b|"
    r"\bbcdedit\b|"
    r"\bvssadmin\s+delete\b|"
    r"\breg(?:\.exe)?\s+(?:delete|add)\s+hk|"
    r"\btakeown\b|"
    r"\bnetsh\s+advfirewall\b|"
    r"\b(?:shutdown|restart-computer|stop-computer|poweroff|reboot|halt)\b|"
    r"\bsystemctl\s+(?:poweroff|reboot|halt)\b|"
    r"\bmkfs(?:\.[a-z0-9]+)?\b|"
    r"\bdd\s+.*\bof=/dev/|"
    r"\brm\s+(?:-[a-z]*r[a-z]*f[a-z]*|-[a-z]*f[a-z]*r[a-z]*)\s+(?:/(?:\*|\s|$)|--no-preserve-root)|"
    r"\bchmod\s+(?:-R\s+)?777\s+/|"
    r"(?:^|\s)-(?:e|ec|enc|encodedcommand)\b|"
    r"\bfrombase64string\b|"
    r"\b(?:iex|invoke-expression)\b|"
    r"\b(?:iwr|invoke-webrequest|irm|invoke-restmethod|curl|wget)\b.*\|\s*(?:iex|invoke-expression|powershell|pwsh|cmd|sh|bash|zsh|dash)\b"
    r")",
    re.IGNORECASE,
)

_CMD_TOKEN_RE = re.compile(r'"([^"]+)"|\'([^\']+)\'|(\S+)')


def _posix_str(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/")


def is_protected_path(path: Path, for_write: bool = False) -> bool:
    """Return True if reading/writing this path would touch secrets, credentials, or OS/startup files."""
    if AUDIT_LOG_PATH and path.name.lower() == AUDIT_LOG_PATH.name.lower():
        return True
    p = _posix_str(path)
    if _SECRET_RE.search(p):
        return True
    if for_write and _SYSTEM_WRITE_RE.search(p):
        return True
    return False


def get_approved_roots(extra_roots: Optional[Iterable[Path]] = None) -> list[Path]:
    """Return deduplicated resolved workspace roots Yum is allowed to manage."""
    candidates = [
        YUM_WORKSPACE_ROOT,
        YUM_PROJECTS_DIR,
        YUM_YOUTUBE_DIR,
        PROJECT_ROOT,
        *PROJECTS.values(),
        *(extra_roots or ()),
    ]
    if OBSIDIAN_VAULT_PATH:
        candidates.append(OBSIDIAN_VAULT_PATH)
    roots: list[Path] = []
    seen: set[str] = set()
    for root in candidates:
        try:
            resolved = Path(root).expanduser().resolve()
        except Exception:
            continue
        key = str(resolved).lower()
        if key not in seen:
            seen.add(key)
            roots.append(resolved)
    return roots


def is_inside_approved_roots(path: Path, extra_roots: Optional[Iterable[Path]] = None) -> bool:
    """Return True if path resolves inside one of Yum's approved workspace roots."""
    try:
        resolved = path.expanduser().resolve()
    except Exception:
        return False
    for root in get_approved_roots(extra_roots):
        try:
            if resolved.is_relative_to(root):
                return True
        except (ValueError, AttributeError):
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                pass
    return False


def validate_path_access(
    path: Path,
    for_write: bool = False,
    require_approved_root: bool = True,
    extra_roots: Optional[Iterable[Path]] = None,
) -> Optional[str]:
    """Return an error reason if path access is disallowed, or None if safe."""
    try:
        resolved = path.expanduser().resolve()
    except Exception as exc:
        return f"Invalid path '{path}': {exc}"

    if is_protected_path(resolved, for_write=for_write):
        return f"Access blocked: '{resolved.name}' is a protected secret, credential, or system path."
    if require_approved_root and not is_inside_approved_roots(resolved, extra_roots=extra_roots):
        return f"Access blocked: '{resolved}' is outside Yum's approved workspace roots."
    return None


def check_command_safety(command: str) -> Optional[str]:
    """
    Validate a shell command against safety.py rules (protected paths & obfuscated/catastrophic ops).
    Returns a rejection message if blocked, or None if allowed to proceed to UI confirmation.
    """
    cmd = (command or "").strip()
    if not cmd:
        return "Error: No command specified."

    normalized = cmd.replace("\\", "/")
    if AUDIT_LOG_PATH and AUDIT_LOG_PATH.name.lower() in normalized.lower():
        return "Command blocked: accessing or modifying the audit log is prohibited."
    if _SECRET_RE.search(normalized):
        return "Command blocked: accessing secret or credential paths is prohibited."
    if _SYSTEM_WRITE_RE.search(normalized):
        return "Command blocked: accessing protected OS or startup paths is prohibited."
    if _HARD_BLOCKED_COMMAND_RE.search(cmd):
        return "Command blocked: obfuscated, destructive, or privileged system operations are prohibited."

    for match in _CMD_TOKEN_RE.finditer(cmd):
        raw_tok = (match.group(1) or match.group(2) or match.group(3) or "").strip()
        if not raw_tok or raw_tok.startswith("-"):
            continue
        cleaned_tok = raw_tok.strip(";,()[]{}")
        if any(sep in cleaned_tok for sep in ("\\", "/", ":")) or cleaned_tok.startswith("."):
            try:
                tok_path = Path(cleaned_tok).expanduser()
                if is_protected_path(tok_path, for_write=True):
                    return f"Command blocked: references protected path '{cleaned_tok}'."
            except Exception:
                pass

    return None


def sanitize_folder_name(raw_name: str, fallback: str = "New Project") -> str:
    """Convert user input like 'shoe website!' into a clean Windows folder name ('Shoe Website')."""
    cleaned = _INVALID_WIN_CHARS.sub(" ", str(raw_name or "")).replace("..", " ")
    cleaned = " ".join(cleaned.split()).strip(" .")
    if not cleaned:
        return fallback
    # Preserve intentional capitalization if the user gave mixed case; title-case all-lower inputs
    return cleaned.title() if cleaned.islower() else cleaned
