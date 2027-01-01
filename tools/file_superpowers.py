"""
Advanced File System Superpowers for Yum:
- Smart folder organizer (categorizes messy Downloads/Desktop or approved workspace folders)
- PC-wide fast file search across drives (guarded against protected secret/credential paths)
"""

import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tools.dispatcher import require_confirmation
from tools.safety import (
    get_approved_roots,
    is_inside_approved_roots,
    is_protected_path,
)

FILE_CATEGORIES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico"},
    "Documents": {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".txt", ".csv", ".epub"},
    "Installers": {".exe", ".msi", ".bat", ".cmd", ".iso", ".deb", ".rpm", ".appimage", ".sh"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Media": {".mp4", ".mkv", ".mov", ".avi", ".mp3", ".wav", ".flac", ".ogg", ".m4a"},
    "Code": {".py", ".js", ".html", ".css", ".json", ".ts", ".cpp", ".c", ".rs", ".java"},
}

_PERSONAL_SUBFOLDERS = ("Downloads", "Desktop", "Documents", "Pictures", "Videos", "Music")


def _get_user_profile() -> Path:
    env_profile = os.environ.get("USERPROFILE")
    if env_profile:
        return Path(env_profile).expanduser().resolve()
    return Path.home().resolve()


def _get_organizable_extra_roots() -> List[Path]:
    """Return user personal folders that organize_folder is explicitly allowed to sort."""
    user_profile = _get_user_profile()
    return [(user_profile / name).resolve() for name in _PERSONAL_SUBFOLDERS]


def _resolve_target_dir(folder_target: str) -> Tuple[Optional[Path], Optional[str]]:
    """
    Resolve and validate a folder target against safety.py roots and protected paths.
    Returns (resolved_path, error_message).
    """
    if not isinstance(folder_target, str) or not folder_target.strip():
        return None, "Please specify a valid folder to organize."

    user_profile = _get_user_profile()
    extra_roots = _get_organizable_extra_roots()
    t = folder_target.lower().strip()

    candidate: Optional[Path] = None
    if t in ("downloads", "download"):
        candidate = user_profile / "Downloads"
    elif t in ("desktop", "desk"):
        candidate = user_profile / "Desktop"
    elif t in ("documents", "docs", "doc"):
        candidate = user_profile / "Documents"
    elif t in ("pictures", "picture", "photos", "photo", "images", "image"):
        candidate = user_profile / "Pictures"
    elif t in ("videos", "video", "movies", "movie", "vdo"):
        candidate = user_profile / "Videos"
    elif t in ("music", "songs", "song"):
        candidate = user_profile / "Music"
    else:
        direct = Path(folder_target.strip()).expanduser()
        if direct.is_absolute() or any(sep in folder_target for sep in ("\\", "/")):
            candidate = direct.resolve()
        else:
            # Search ONLY inside approved workspace roots and personal folders
            clean_name = (
                t.replace("folder", "")
                .replace("file", "")
                .replace("inside with", "")
                .replace("inside", "")
                .strip()
            )
            parts = clean_name.split()
            search_bases = get_approved_roots(extra_roots=extra_roots)
            if parts:
                for base in search_bases:
                    if not base.is_dir():
                        continue
                    curr = base
                    matched = True
                    for part in parts:
                        found = False
                        try:
                            for child in curr.iterdir():
                                if child.is_dir() and child.name.lower() == part:
                                    curr = child
                                    found = True
                                    break
                        except OSError:
                            pass
                        if not found:
                            matched = False
                            break
                    if matched and curr.is_dir():
                        candidate = curr.resolve()
                        break

    if candidate is None:
        return None, f"Directory '{folder_target}' was not found inside approved folders."

    resolved = candidate.resolve()

    # Never allow organizing drive roots or the top-level user profile directory
    if resolved == resolved.parent or resolved == user_profile:
        return None, f"Access blocked: refusing to organize root directory '{resolved}'."

    if is_protected_path(resolved, for_write=True):
        return None, f"Access blocked: '{resolved}' is a protected system or secret directory."

    if not is_inside_approved_roots(resolved, extra_roots=extra_roots):
        return None, f"Access blocked: '{resolved}' is outside Yum's approved roots and personal folders."

    if not resolved.exists() or not resolved.is_dir():
        return None, f"Directory '{folder_target}' does not exist or cannot be accessed."

    return resolved, None


def organize_folder(folder_target: str = "downloads") -> str:
    """
    Automatically sort files in a safe user or approved workspace folder into subfolders
    (Images, Documents, Installers, Archives, Media, Code, Other).
    Enforces tools.safety checks and requires explicit UI confirmation.
    """
    target_path, err = _resolve_target_dir(folder_target)
    if err or target_path is None:
        return err or f"Directory '{folder_target}' does not exist or cannot be accessed."

    approved, deny_msg = require_confirmation(
        "organize_folder",
        f"Move and organize files inside '{target_path}'?",
    )
    if not approved:
        return deny_msg

    organized_counts: Dict[str, int] = {cat: 0 for cat in FILE_CATEGORIES}
    skipped_count = 0

    for item in target_path.iterdir():
        # Never touch directories, hidden files, symlinks, or protected secret/system files
        if item.is_dir() or item.is_symlink() or item.name.startswith("."):
            continue
        if is_protected_path(item, for_write=True):
            skipped_count += 1
            continue

        ext = item.suffix.lower()
        matched_cat = None

        for cat, extensions in FILE_CATEGORIES.items():
            if ext in extensions:
                matched_cat = cat
                break

        if not matched_cat:
            matched_cat = "Other"
            if matched_cat not in organized_counts:
                organized_counts[matched_cat] = 0

        dest_folder = (target_path / matched_cat).resolve()
        if not dest_folder.is_relative_to(target_path) or is_protected_path(dest_folder, for_write=True):
            skipped_count += 1
            continue
        dest_folder.mkdir(exist_ok=True)

        dest_path = dest_folder / item.name
        if dest_path.exists():
            base = item.stem
            dest_path = dest_folder / f"{base}_{int(os.path.getmtime(item))}{ext}"

        if is_protected_path(dest_path, for_write=True):
            skipped_count += 1
            continue

        try:
            shutil.move(str(item), str(dest_path))
            organized_counts[matched_cat] += 1
        except Exception:
            skipped_count += 1

    summary_parts = [f"{count} {cat}" for cat, count in organized_counts.items() if count > 0]
    if not summary_parts:
        return f"The {target_path.name} folder is already clean. No loose files needed sorting."

    extra = f" ({skipped_count} skipped)" if skipped_count else ""
    return f"Organized {target_path.name}: moved " + ", ".join(summary_parts) + f".{extra}"


def search_pc_files(query: str, drive: str = "d", max_results: int = 15) -> str:
    """
    Fast search for files matching a keyword across a specific drive or the system.
    Filters out protected secret, credential, and audit paths via tools.safety.
    """
    clean_q = (query or "").strip().lower()
    if not clean_q:
        return "Please provide a search term or file name."

    try:
        limit = max(1, min(100, int(max_results or 15)))
    except (TypeError, ValueError):
        limit = 15

    from tools.windows_tools import get_fixed_drives

    available_drives = get_fixed_drives()
    drives_to_search: List[str] = []
    clean_drive = (drive or ("d" if sys.platform == "win32" else "")).strip()
    clean_drive_lower = clean_drive.lower()

    if sys.platform != "win32":
        if clean_drive and (clean_drive.startswith(("/", "~")) or os.path.isdir(os.path.expanduser(clean_drive))):
            drives_to_search = [str(Path(clean_drive).expanduser().resolve())]
        elif clean_drive_lower in ("all", "*"):
            drives_to_search = [str(_get_user_profile())]
        else:
            drives_to_search = [str(_get_user_profile())]
    elif clean_drive_lower in ("all", "*"):
        drives_to_search = available_drives
    else:
        letter = clean_drive_lower.upper()[:1]
        if letter.isalpha():
            target_root = f"{letter}:\\"
            if target_root in available_drives or os.path.exists(target_root):
                drives_to_search = [target_root]
            else:
                drives_to_search = available_drives[:1]
        else:
            drives_to_search = available_drives[:1]

    matches: List[str] = []
    skip_dirs = {
        "$recycle.bin", "system volume information", "windows", "node_modules",
        "appdata", ".git", ".gemini", ".ssh", ".aws", ".gnupg", ".azure",
        "__pycache__", "program files", "program files (x86)",
        "proc", "sys", "dev", "run", "snap", ".cache",
    }

    for root_dir in drives_to_search:
        for root, dirs, files in os.walk(root_dir, topdown=True):
            # Prune noisy & protected directories in-place
            kept_dirs = []
            for d in dirs:
                if d.lower() in skip_dirs:
                    continue
                if is_protected_path(Path(root) / d, for_write=False):
                    continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs

            for file in files:
                if clean_q in file.lower():
                    full_path = Path(root) / file
                    if is_protected_path(full_path, for_write=False):
                        continue
                    matches.append(str(full_path))
                    if len(matches) >= limit:
                        break
            if len(matches) >= limit:
                break
        if len(matches) >= limit:
            break

    if not matches:
        return f"No files found matching '{query}' on drive {drive}."

    results_text = "\n".join([f"• {m}" for m in matches])
    return f"Found {len(matches)} match{'es' if len(matches) != 1 else ''} for '{query}':\n{results_text}"
