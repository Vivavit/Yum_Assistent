"""
Obsidian Vault integration tools for Yum.
Creates new Markdown notes in 00 Inbox (or any vault folder), appends to 01 Daily notes,
searches/reads notes, and opens them directly in Obsidian via the obsidian:// URI scheme.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import List, Optional
from urllib.parse import quote

from config import OBSIDIAN_DAILY_DIR, OBSIDIAN_INBOX_DIR, OBSIDIAN_VAULT_PATH
from tools.safety import is_protected_path

_MAX_READ_BYTES = 100_000
_SKIP_DIRS = {".obsidian", ".trash", ".git", "node_modules"}
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _get_vault_path() -> Optional[Path]:
    """Return the configured Obsidian vault Path if it exists on disk."""
    if not OBSIDIAN_VAULT_PATH:
        return None
    vault = Path(OBSIDIAN_VAULT_PATH).expanduser().resolve()
    return vault if vault.is_dir() else None


def _sanitize_note_title(title: str) -> str:
    clean = _INVALID_FILENAME_CHARS.sub("", str(title or "").strip())
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    if clean.lower().endswith(".md"):
        clean = clean[:-3].strip(" .")
    return clean[:120] or f"Note {datetime.now().strftime('%Y-%m-%d %H-%M')}"


def _open_obsidian_uri(vault: Path, note_path: Path) -> bool:
    """Open a note inside Obsidian using the obsidian://open URI scheme."""
    try:
        rel_posix = note_path.resolve().relative_to(vault.resolve()).as_posix()
        uri = f"obsidian://open?vault={quote(vault.name)}&file={quote(rel_posix)}"
        if sys.platform == "win32" and hasattr(os, "startfile"):
            os.startfile(uri)
            return True
        opener = shutil.which("xdg-open") or shutil.which("open")
        if opener:
            subprocess.Popen([opener, uri], shell=False, start_new_session=True)
            return True
    except Exception:
        pass
    return False


def _iter_vault_markdown_files(base_dir: Path) -> List[Path]:
    files: List[Path] = []
    if not base_dir.is_dir():
        return files
    for path in sorted(base_dir.rglob("*.md")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def _resolve_existing_note(vault: Path, note_name: str) -> Optional[Path]:
    """Find an existing .md note by relative path, exact title/stem, or case-insensitive substring."""
    raw = str(note_name or "").strip().strip("[]")
    if not raw:
        return None

    # 1. Direct relative path inside vault
    candidates = [raw, f"{raw}.md"] if not raw.lower().endswith(".md") else [raw]
    for cand in candidates:
        p = (vault / cand).resolve()
        try:
            if p.is_relative_to(vault) and p.is_file() and not is_protected_path(p):
                return p
        except Exception:
            pass

    # 2. Exact stem match, then substring match across vault
    norm_q = raw[:-3].lower() if raw.lower().endswith(".md") else raw.lower()
    all_notes = _iter_vault_markdown_files(vault)
    for p in all_notes:
        if p.stem.lower() == norm_q:
            return p
    for p in all_notes:
        if norm_q in p.stem.lower() or norm_q in p.relative_to(vault).as_posix().lower():
            return p
    return None


def _parse_tags(tags: Optional[str]) -> List[str]:
    if not tags:
        return []
    raw_items = re.split(r"[,\s]+", str(tags).strip())
    cleaned = []
    for item in raw_items:
        tag = item.strip().lstrip("#")
        if tag and tag not in cleaned:
            cleaned.append(tag)
    return cleaned


def obsidian_create_note(
    title: str,
    content: str,
    folder: str = "",
    tags: str = "",
    open_in_obsidian: bool = True,
) -> str:
    """Create a brand-new Markdown note in the Obsidian vault (default folder: 00 Inbox) and open it in Obsidian."""
    vault = _get_vault_path()
    if vault is None:
        return "Obsidian vault is not configured. Set OBSIDIAN_VAULT_PATH in .env to your Obsidian vault folder."

    clean_title = _sanitize_note_title(title)
    target_folder = (folder or OBSIDIAN_INBOX_DIR or "00 Inbox").strip().strip("/\\")
    dest_dir = (vault / target_folder).resolve() if target_folder else vault
    if not dest_dir.is_relative_to(vault) or is_protected_path(dest_dir, for_write=True):
        return "Cannot create a note outside the configured Obsidian vault."

    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        note_path = (dest_dir / f"{clean_title}.md").resolve()
        if note_path.exists():
            counter = 2
            while True:
                candidate = (dest_dir / f"{clean_title} {counter}.md").resolve()
                if not candidate.exists():
                    note_path = candidate
                    break
                counter += 1

        if not note_path.is_relative_to(vault) or is_protected_path(note_path, for_write=True):
            return "Cannot write note outside the Obsidian vault."

        body = str(content or "").strip()
        if body.startswith("---"):
            full_text = body + "\n"
        else:
            tag_list = _parse_tags(tags)
            fm_lines = [
                "---",
                f"created: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            ]
            if tag_list:
                fm_lines.append("tags:")
                for t in tag_list:
                    fm_lines.append(f"  - {t}")
            fm_lines.append("---")
            header = f"# {clean_title}\n\n" if not body.startswith("#") else ""
            full_text = "\n".join(fm_lines) + "\n\n" + header + body + "\n"

        note_path.write_text(full_text, encoding="utf-8")
        rel_path = note_path.relative_to(vault).as_posix()

        opened = _open_obsidian_uri(vault, note_path) if open_in_obsidian else False

        try:
            from server.bridge import get_bridge
            get_bridge().emit_card(
                title=f"Obsidian: {note_path.stem}",
                content=(body[:260] + "...") if len(body) > 260 else body,
                card_type="note",
                meta={"file": note_path.name, "path": str(note_path)},
            )
        except Exception:
            pass

        suffix = " and opened it in Obsidian." if opened else "."
        return f"Created new Obsidian note '{rel_path}'{suffix}"
    except OSError as error:
        return f"Failed to create Obsidian note: {error}"


def obsidian_append_daily(
    content: str,
    heading: str = "",
    open_in_obsidian: bool = False,
) -> str:
    """Append a timestamped entry to today's Obsidian daily note (01 Daily/YYYY-MM-DD.md)."""
    vault = _get_vault_path()
    if vault is None:
        return "Obsidian vault is not configured. Set OBSIDIAN_VAULT_PATH in .env to your Obsidian vault folder."

    clean_content = str(content or "").strip()
    if not clean_content:
        return "I need some note text to add to today's daily note."

    today_str = datetime.now().strftime("%Y-%m-%d")
    time_str = datetime.now().strftime("%H:%M")
    daily_dir = (vault / (OBSIDIAN_DAILY_DIR or "01 Daily")).resolve()
    if not daily_dir.is_relative_to(vault) or is_protected_path(daily_dir, for_write=True):
        return "Daily notes folder is outside the Obsidian vault."

    try:
        daily_dir.mkdir(parents=True, exist_ok=True)
        daily_path = (daily_dir / f"{today_str}.md").resolve()
        if not daily_path.exists():
            daily_path.write_text(
                f"---\ncreated: {today_str}\ntags:\n  - daily\n---\n\n# {today_str}\n",
                encoding="utf-8",
            )

        section = f"\n## {heading.strip()}\n" if heading and heading.strip() else ""
        entry = f"{section}\n- **{time_str}** — {clean_content}\n"
        with open(daily_path, "a", encoding="utf-8") as f:
            f.write(entry)

        opened = _open_obsidian_uri(vault, daily_path) if open_in_obsidian else False
        rel_path = daily_path.relative_to(vault).as_posix()
        suffix = " and opened it in Obsidian." if opened else "."
        return f"Added entry to today's Obsidian daily note '{rel_path}'{suffix}"
    except OSError as error:
        return f"Failed to update daily note: {error}"


def obsidian_search_notes(query: str, folder: str = "", limit: int = 10) -> str:
    """Search Obsidian vault note titles and contents for a keyword or phrase."""
    vault = _get_vault_path()
    if vault is None:
        return "Obsidian vault is not configured. Set OBSIDIAN_VAULT_PATH in .env to your Obsidian vault folder."

    clean_q = str(query or "").strip().lower()
    if not clean_q:
        return "I need a search query for your Obsidian vault."

    search_root = (vault / folder.strip().strip("/\\")).resolve() if folder and folder.strip() else vault
    if not search_root.is_relative_to(vault) or not search_root.is_dir():
        return f"Folder '{folder}' was not found inside your Obsidian vault."

    cap = max(1, min(int(limit or 10), 25))
    matches: List[str] = []
    for path in _iter_vault_markdown_files(search_root):
        rel = path.relative_to(vault).as_posix()
        title_hit = clean_q in path.stem.lower() or clean_q in rel.lower()
        snippet = ""
        try:
            if path.stat().st_size <= _MAX_READ_BYTES:
                text = path.read_text(encoding="utf-8", errors="ignore")
                idx = text.lower().find(clean_q)
                if idx != -1:
                    start = max(0, idx - 40)
                    end = min(len(text), idx + 100)
                    snippet = " ".join(text[start:end].split())
        except OSError:
            pass

        if title_hit or snippet:
            line = f"- {rel}" + (f" — \"{snippet}\"" if snippet else "")
            matches.append(line)
            if len(matches) >= cap:
                break

    if not matches:
        return f"No Obsidian notes matched '{query}'."
    return f"Found {len(matches)} Obsidian note(s) for '{query}':\n" + "\n".join(matches)


def obsidian_read_note(note_name: str) -> str:
    """Read the contents of an Obsidian note by title or relative path."""
    vault = _get_vault_path()
    if vault is None:
        return "Obsidian vault is not configured. Set OBSIDIAN_VAULT_PATH in .env to your Obsidian vault folder."

    note_path = _resolve_existing_note(vault, note_name)
    if note_path is None:
        return f"I couldn't find an Obsidian note matching '{note_name}'."
    if note_path.stat().st_size > _MAX_READ_BYTES:
        return f"Obsidian note '{note_path.name}' is too large to read safely."
    try:
        rel = note_path.relative_to(vault).as_posix()
        text = note_path.read_text(encoding="utf-8")
        return f"Note: {rel}\n\n{text}"
    except OSError as error:
        return f"Couldn't read Obsidian note '{note_name}': {error}"


def obsidian_open_note(note_name: str) -> str:
    """Open an existing note directly inside the Obsidian app."""
    vault = _get_vault_path()
    if vault is None:
        return "Obsidian vault is not configured. Set OBSIDIAN_VAULT_PATH in .env to your Obsidian vault folder."

    note_path = _resolve_existing_note(vault, note_name)
    if note_path is None:
        return f"I couldn't find an Obsidian note matching '{note_name}'."
    rel = note_path.relative_to(vault).as_posix()
    if _open_obsidian_uri(vault, note_path):
        return f"Opened '{rel}' in Obsidian."
    return f"Found '{rel}', but couldn't launch the Obsidian URI handler."
