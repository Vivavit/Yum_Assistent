"""
Project workspace management tools for Yum.
Manages user projects inside Yum's configured workspace directories
(YUM_PROJECTS_DIR / YUM_YOUTUBE_DIR) plus Yum's own repo, all guarded by tools.safety.
"""

import json
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config import (
    PROJECT_ROOT,
    PROJECTS,
    YUM_PROJECTS_DIR,
    YUM_WORKSPACE_ROOT,
    YUM_YOUTUBE_DIR,
)
from tools.safety import (
    is_inside_approved_roots,
    is_protected_path,
    sanitize_folder_name,
)

MAX_READ_FILE_BYTES = 100_000
TEXT_FILE_EXTENSIONS = {
    ".py", ".txt", ".md", ".json", ".toml", ".yaml", ".yml", ".ini",
    ".cfg", ".csv", ".html", ".css", ".js", ".ts", ".tsx", ".jsx",
}


def resolve_project_path(relative_path: str, for_write: bool = False) -> Optional[Path]:
    """Resolve a path safely within Yum's configured workspace or approved PROJECTS."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return None
    raw = Path(relative_path.strip()).expanduser()
    if raw.is_absolute():
        candidate = raw.resolve()
    else:
        first_lower = raw.parts[0].lower() if raw.parts else ""
        sub = Path(*raw.parts[1:]) if len(raw.parts) > 1 else Path(".")
        if first_lower in ("youtube", "yt"):
            candidate = (YUM_YOUTUBE_DIR / sub).resolve()
        elif first_lower in ("project", "projects"):
            candidate = (YUM_PROJECTS_DIR / sub).resolve()
        elif first_lower in ("ai assistent", "yum project"):
            candidate = (PROJECT_ROOT / sub).resolve()
        elif for_write:
            candidate = (YUM_PROJECTS_DIR / raw).resolve()
        else:
            for base_dir in (YUM_PROJECTS_DIR, YUM_YOUTUBE_DIR, YUM_WORKSPACE_ROOT):
                possible = (base_dir / raw).resolve()
                if possible.exists():
                    candidate = possible
                    break
            else:
                candidate = (PROJECT_ROOT / raw).resolve()

    if not is_inside_approved_roots(candidate):
        return None
    if is_protected_path(candidate, for_write=for_write):
        return None
    return candidate


def _discover_projects() -> List[Tuple[str, Path]]:
    """Return all known projects: (display_name, path) across configured workspace dirs and PROJECTS."""
    found: List[Tuple[str, Path]] = []
    seen: set[str] = set()

    for base_dir in (YUM_PROJECTS_DIR, YUM_YOUTUBE_DIR):
        if base_dir.is_dir():
            for child in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir() and not child.name.startswith("."):
                    key = str(child.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        found.append((child.name, child.resolve()))

    for name, path in PROJECTS.items():
        try:
            resolved = Path(path).resolve()
        except Exception:
            continue
        if resolved.is_dir():
            key = str(resolved).lower()
            if key not in seen:
                seen.add(key)
                found.append((name, resolved))
    return found


def _find_project_by_name(query: str) -> Optional[Tuple[str, Path]]:
    """Find a project by exact, normalized, or substring match (also accepts an absolute path inside approved roots)."""
    if not isinstance(query, str) or not query.strip():
        return None
    raw = query.strip()
    if Path(raw).is_absolute():
        resolved = resolve_project_path(raw)
        if resolved and resolved.is_dir():
            return (resolved.name, resolved)

    norm_q = " ".join(raw.lower().replace("-", " ").replace("_", " ").split())
    projects = _discover_projects()

    for name, path in projects:
        norm_name = " ".join(name.lower().replace("-", " ").replace("_", " ").split())
        if norm_name == norm_q:
            return (name, path)
    for name, path in projects:
        norm_name = " ".join(name.lower().replace("-", " ").replace("_", " ").split())
        if norm_q in norm_name or norm_name in norm_q:
            return (name, path)
    return None


def _detect_project_type_and_run(project_path: Path) -> Tuple[str, str]:
    """Return (type_label, run_hint) for a project folder."""
    uprojects = list(project_path.glob("*.uproject"))
    if uprojects:
        return ("unreal", f"Open {uprojects[0].name}")

    pkg_json = project_path / "package.json"
    if pkg_json.is_file():
        try:
            scripts = json.loads(pkg_json.read_text(encoding="utf-8")).get("scripts", {})
            for key in ("dev", "start"):
                if key in scripts:
                    return ("node", f"npm run {key}")
        except Exception:
            pass
        return ("node", "npm start")

    index_html = project_path / "index.html"
    if index_html.is_file():
        return ("website", "Open index.html in browser")

    for entry in ("main.py", "app.py", "run.py", "yum_assistant.py"):
        if (project_path / entry).is_file():
            return ("python", f"python {entry}")

    return ("folder", "Open in File Explorer" if sys.platform == "win32" else "Open in File Manager")


def _open_path_in_file_manager(path: Path) -> None:
    """Open a file or folder with the OS default file manager / launcher."""
    if sys.platform == "win32" and hasattr(os, "startfile"):
        os.startfile(str(path))
        return
    opener = shutil.which("xdg-open") or shutil.which("open")
    if not opener:
        raise OSError("Neither 'xdg-open' nor 'open' was found to open paths on this OS.")
    subprocess.Popen([opener, str(path)], shell=False, start_new_session=True)


def list_projects() -> str:
    """List all discovered projects across Yum's workspace and repo."""
    projects = _discover_projects()
    if not projects:
        return f"No projects found yet in {YUM_PROJECTS_DIR}. Want me to create one or suggest some ideas?"
    lines = [f"Found {len(projects)} project(s):"]
    for name, path in projects:
        ptype, run_hint = _detect_project_type_and_run(path)
        lines.append(f"- {name} [{ptype}] -> {path} (run: {run_hint})")
    return "\n".join(lines)


def create_new_project(
    project_name: str,
    project_type: str = "general",
    description: str = "",
    subfolder: str = "project",
    initial_files: Optional[Dict[str, str]] = None,
) -> str:
    """Create a new project folder inside YUM_PROJECTS_DIR (or YUM_YOUTUBE_DIR when subfolder='youtube')."""
    if not isinstance(project_name, str) or not project_name.strip():
        return "I need a project name before creating a folder. What would you like to call it?"

    clean_name = sanitize_folder_name(project_name)
    base_dir = YUM_YOUTUBE_DIR if str(subfolder or "").strip().lower() in ("youtube", "yt", "video") else YUM_PROJECTS_DIR
    project_dir = (base_dir / clean_name).resolve()

    if not is_inside_approved_roots(project_dir) or is_protected_path(project_dir, for_write=True):
        return "Cannot create project outside Yum's approved workspace."

    try:
        already_existed = project_dir.exists()
        project_dir.mkdir(parents=True, exist_ok=True)

        written_files: List[str] = []
        readme_path = project_dir / "README.md"
        if not readme_path.exists():
            readme_lines = [
                f"# {clean_name}",
                "",
                f"- **Type:** {project_type or 'general'}",
            ]
            if description:
                readme_lines.append(f"- **Goal:** {description.strip()}")
            readme_path.write_text("\n".join(readme_lines) + "\n", encoding="utf-8")
            written_files.append("README.md")

        if isinstance(initial_files, dict):
            for rel_file, content in initial_files.items():
                if not isinstance(rel_file, str) or not rel_file.strip():
                    continue
                target = (project_dir / rel_file.strip()).resolve()
                if not target.is_relative_to(project_dir) or is_protected_path(target, for_write=True):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(content or ""), encoding="utf-8")
                written_files.append(rel_file.strip())

        try:
            from server.bridge import get_bridge
            get_bridge().emit_card(
                title=f"Project Ready: {clean_name}",
                content=f"{project_dir}\nFiles: {', '.join(written_files) or 'existing folder'}",
                card_type="file",
                meta={"path": str(project_dir)},
            )
        except Exception:
            pass

        status_word = "Updated" if already_existed else "Created"
        files_note = f" with {', '.join(written_files)}" if written_files else ""
        return f"{status_word} project '{clean_name}' at {project_dir}{files_note}."
    except OSError as error:
        return f"Failed to create project '{clean_name}': {error}"


def list_project_files(subfolder: str = "") -> str:
    """List a bounded set of files inside the approved project or Yum workspace folder."""
    if not subfolder.strip():
        folder = YUM_PROJECTS_DIR if YUM_PROJECTS_DIR.is_dir() else PROJECT_ROOT
    else:
        matched = _find_project_by_name(subfolder)
        folder = matched[1] if matched else resolve_project_path(subfolder)
    if folder is None or not folder.is_dir():
        return "That project folder is not available or is outside the approved workspace."

    files = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or any(part in {".git", "__pycache__", "node_modules"} for part in path.parts):
            continue
        files.append(str(path.relative_to(folder)))
        if len(files) >= 200:
            break
    return "\n".join(files) if files else f"Folder {folder} is empty."


def read_project_file(relative_path: str) -> str:
    """Read a bounded, non-sensitive text file inside the approved workspace."""
    path = resolve_project_path(relative_path, for_write=False)
    if path is None or not path.is_file():
        return f"I can only read an existing non-secret file inside {YUM_WORKSPACE_ROOT} or the approved project."
    if path.suffix.lower() not in TEXT_FILE_EXTENSIONS:
        return "I can only read approved text files, not binary files."
    if path.stat().st_size > MAX_READ_FILE_BYTES:
        return "That file is too large to read safely."
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "That file is not valid UTF-8 text."
    except OSError as error:
        return f"I couldn't read that file: {error}"


def create_project_file(relative_path: str, content: str = "") -> str:
    """Create a new file inside Yum's configured workspace or approved project directory."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return "I need a valid file name to create."
    path = resolve_project_path(relative_path, for_write=True)
    if path is None:
        return "Cannot create file outside Yum's approved workspace or inside a protected path."
    if path.exists():
        return f"File '{relative_path}' already exists. Use write_project_file to overwrite or append."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content or "", encoding="utf-8")
        try:
            from server.bridge import get_bridge
            get_bridge().emit_card(
                title=f"File Created: {path.name}",
                content=(content[:260] + "...") if len(content) > 260 else (content or "(empty file)"),
                card_type="file",
                meta={"path": str(path)},
            )
        except Exception:
            pass
        return f"Successfully created file '{path}' ({len(content)} characters)."
    except OSError as error:
        return f"Failed to create file: {error}"


def write_project_file(relative_path: str, content: str, mode: str = "write") -> str:
    """Write or overwrite content in a file inside Yum's workspace or approved project directory."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return "I need a valid file path to write to."
    path = resolve_project_path(relative_path, for_write=True)
    if path is None:
        return "Cannot write outside Yum's approved workspace or to a protected file."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if mode == "append" and path.exists():
            with open(path, "a", encoding="utf-8") as f:
                f.write(content)
            return f"Successfully appended content to '{path}'."
        path.write_text(content, encoding="utf-8")
        try:
            from server.bridge import get_bridge
            get_bridge().emit_card(
                title=f"File Updated: {path.name}",
                content=(content[:260] + "...") if len(content) > 260 else content,
                card_type="file",
                meta={"path": str(path)},
            )
        except Exception:
            pass
        return f"Successfully wrote to '{path}' ({len(content)} characters)."
    except OSError as error:
        return f"Failed to write file: {error}"


def create_project_folder(relative_path: str) -> str:
    """Create a folder/directory inside YUM_PROJECTS_DIR (or YUM_YOUTUBE_DIR)."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return "I need a folder name to create."
    raw = Path(relative_path.strip()).expanduser()
    target = relative_path
    if not raw.is_absolute() and len(raw.parts) == 1 and raw.parts[0].lower() not in ("youtube", "yt", "project", "projects"):
        target = sanitize_folder_name(relative_path)
    path = resolve_project_path(target, for_write=True)
    if path is None:
        return "Cannot create folder outside Yum's approved workspace."
    try:
        path.mkdir(parents=True, exist_ok=True)
        return f"Successfully created folder '{path}'."
    except OSError as error:
        return f"Failed to create folder: {error}"


def append_project_note(note_name: str, note_content: str, new_file: bool = True) -> str:
    """Save a note or script as a new .md file (default) or append to an existing one inside Youtube or Notes."""
    from datetime import datetime
    if not isinstance(note_name, str) or not note_name.strip():
        note_name = "note"
    raw_stem = note_name.strip()
    if raw_stem.lower().endswith(".md"):
        raw_stem = raw_stem[:-3]
    elif raw_stem.lower().endswith(".txt"):
        raw_stem = raw_stem[:-4]

    clean_stem = "".join(c for c in raw_stem if c.isalnum() or c in ("-", "_", " ")).strip().replace(" ", "_")
    if not clean_stem:
        clean_stem = "note"
    ext = ".txt" if note_name.strip().lower().endswith(".txt") else ".md"

    lower_name = note_name.lower()
    if any(keyword in lower_name for keyword in ("youtube", "script", "video")):
        notes_dir = YUM_YOUTUBE_DIR
    else:
        notes_dir = YUM_WORKSPACE_ROOT / "Notes"

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    try:
        try:
            notes_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            notes_dir = PROJECT_ROOT / "notes"
            notes_dir.mkdir(parents=True, exist_ok=True)

        clean_name = f"{clean_stem}{ext}"
        note_path = (notes_dir / clean_name).resolve()
        if new_file and note_path.exists():
            counter = 2
            while True:
                candidate = (notes_dir / f"{clean_stem}_{counter}{ext}").resolve()
                if not candidate.exists():
                    note_path = candidate
                    clean_name = candidate.name
                    break
                counter += 1

        if not is_inside_approved_roots(note_path) or is_protected_path(note_path, for_write=True):
            return "Cannot save note outside Yum's approved workspace or to a protected path."

        if new_file or not note_path.exists():
            body = note_content.strip()
            header = f"# {raw_stem or clean_stem}\n\n" if not body.startswith("#") else ""
            note_path.write_text(f"{header}{body}\n", encoding="utf-8")
        else:
            entry = f"\n\n---\n\n### {timestamp}\n{note_content.strip()}\n"
            with open(note_path, "a", encoding="utf-8") as f:
                f.write(entry)

        try:
            from server.bridge import get_bridge
            get_bridge().emit_card(
                title=f"Note: {clean_name}",
                content=note_content[:260] + ("..." if len(note_content) > 260 else ""),
                card_type="note",
                meta={"file": clean_name, "path": str(note_path)},
            )
        except Exception:
            pass

        return f"Saved note to new file '{note_path}'." if new_file else f"Appended note to '{note_path}'."
    except OSError as error:
        return f"Failed to save note: {error}"


def open_project(project: str, open_with: str = "vscode") -> str:
    """Open any project in Yum's workspace or PROJECTS using VS Code or File Explorer."""
    from tools.system_tools import find_vscode

    if not isinstance(project, str) or not project.strip():
        return "I need the name of a project to open."

    match = _find_project_by_name(project)
    if match is None:
        available = ", ".join(name for name, _ in _discover_projects()) or "none yet"
        return f"I couldn't find a project named '{project}'. Available projects: {available}."

    proj_name, project_path = match
    if str(open_with or "").lower().strip() in ("explorer", "folder", "files"):
        try:
            _open_path_in_file_manager(project_path)
            return f"Opened '{proj_name}' in File Explorer ({project_path})."
        except OSError as error:
            return f"I couldn't open '{proj_name}' in File Explorer: {error}"

    vscode_path = find_vscode()
    if not vscode_path:
        try:
            _open_path_in_file_manager(project_path)
            return f"VS Code wasn't found, so I opened '{proj_name}' in File Explorer ({project_path})."
        except OSError as error:
            return f"I couldn't open '{proj_name}': {error}"

    try:
        popen_kwargs = {} if sys.platform == "win32" else {"start_new_session": True}
        subprocess.Popen([vscode_path, str(project_path)], shell=False, **popen_kwargs)
        return f"Opened project '{proj_name}' in VS Code ({project_path})."
    except OSError as error:
        return f"I couldn't open '{proj_name}' in VS Code: {error}"


def run_project(project: str) -> str:
    """Detect how to run a project in Yum's workspace (website, Node, Python, Unreal) and launch it."""
    if not isinstance(project, str) or not project.strip():
        return "Which project would you like me to run?"

    match = _find_project_by_name(project)
    if match is None:
        available = ", ".join(name for name, _ in _discover_projects()) or "none yet"
        return f"I couldn't find a project named '{project}'. Available projects: {available}."

    proj_name, project_path = match
    if not is_inside_approved_roots(project_path) or is_protected_path(project_path, for_write=False):
        return f"Cannot run '{proj_name}': project path is outside Yum's approved workspace."

    from tools.dispatcher import require_confirmation
    approved, deny_msg = require_confirmation("run_project", f"Run project '{proj_name}' ({project_path})?")
    if not approved:
        return deny_msg

    ptype, run_hint = _detect_project_type_and_run(project_path)
    popen_kwargs = (
        {"creationflags": getattr(subprocess, "CREATE_NEW_CONSOLE", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )

    try:
        if ptype == "unreal":
            uproj = next(project_path.glob("*.uproject"))
            _open_path_in_file_manager(uproj)
            return f"Launching Unreal project '{proj_name}' ({uproj.name})."

        if ptype == "website":
            index_html = project_path / "index.html"
            webbrowser.open(index_html.as_uri())
            return f"Opened website '{proj_name}' in your browser ({index_html})."

        if ptype == "node":
            script = "dev" if "npm run dev" in run_hint else "start"
            if sys.platform == "win32":
                npm_exe = shutil.which("npm.cmd") or shutil.which("npm") or "npm.cmd"
            else:
                npm_exe = shutil.which("npm") or "npm"
            subprocess.Popen(
                [npm_exe, "run", script],
                cwd=str(project_path),
                shell=False,
                **popen_kwargs,
            )
            return f"Started Node project '{proj_name}' with npm run {script}."

        if ptype == "python":
            entry = run_hint.replace("python ", "", 1).strip()
            allowed_entries = {"main.py", "app.py", "run.py", "yum_assistant.py"}
            if entry not in allowed_entries:
                return f"Blocked running unexpected Python entry point '{entry}' in '{proj_name}'."
            entry_path = (project_path / entry).resolve()
            if not entry_path.is_file() or not is_inside_approved_roots(entry_path):
                return f"Entry file '{entry}' is not valid inside '{proj_name}'."
            subprocess.Popen(
                [sys.executable, str(entry_path)],
                cwd=str(project_path),
                shell=False,
                **popen_kwargs,
            )
            return f"Started Python project '{proj_name}' with python {entry}."

        _open_path_in_file_manager(project_path)
        return f"I didn't find a runnable entry file in '{proj_name}', so I opened the folder ({project_path})."
    except OSError as error:
        return f"I couldn't run '{proj_name}': {error}"


def _close_window_by_hwnd(hwnd: int) -> bool:
    """Gracefully request a single window to close (WM_CLOSE on Windows, wmctrl/xdotool on Linux)."""
    if not hwnd:
        return False
    if sys.platform == "win32":
        import ctypes
        WM_CLOSE = 0x0010
        try:
            return bool(ctypes.windll.user32.PostMessageW(int(hwnd), WM_CLOSE, 0, 0))
        except Exception:
            return False

    wmctrl = shutil.which("wmctrl")
    if wmctrl:
        try:
            res = subprocess.run(
                [wmctrl, "-ic", hex(int(hwnd))],
                capture_output=True,
                timeout=3,
                shell=False,
            )
            if res.returncode == 0:
                return True
        except Exception:
            pass
    xdotool = shutil.which("xdotool")
    if xdotool:
        try:
            res = subprocess.run(
                [xdotool, "windowclose", str(int(hwnd))],
                capture_output=True,
                timeout=3,
                shell=False,
            )
            return res.returncode == 0
        except Exception:
            pass
    return False


_PROJECT_EDITOR_PROCESSES = {
    "code.exe",
    "code",
    "cursor.exe",
    "cursor",
    "unrealeditor.exe",
    "ue4editor.exe",
    "pycharm64.exe",
    "webstorm64.exe",
    "devenv.exe",
    "explorer.exe",
    "obsidian.exe",
}


def close_project(project: str = "") -> str:
    """Close an open project window (VS Code, Unreal, Explorer, etc.) by project name or active IDE window."""
    from tools.win32_utils import enumerate_visible_windows, get_foreground_window_info

    windows = enumerate_visible_windows(skip_titles={"Program Manager", "Screen Overlay"}, include_process=True)
    if not windows:
        return "I couldn't find any open windows to close."

    clean_query = str(project or "").strip()
    target_names: List[str] = []
    display_label = clean_query

    if clean_query:
        match = _find_project_by_name(clean_query)
        if match is not None:
            display_label = match[0]
            target_names.append(match[0].lower())
            folder_name = match[1].name.lower()
            if folder_name not in target_names:
                target_names.append(folder_name)
        if clean_query.lower() not in target_names:
            target_names.append(clean_query.lower())

        matched_windows = []
        for win in windows:
            title_lower = (win.get("title") or "").lower()
            proc_lower = (win.get("process") or "").lower()
            # Never close Yum's own Electron overlay/window
            if "yum" in title_lower and proc_lower in {"electron.exe", "electron"}:
                continue
            if any(name in title_lower for name in target_names):
                matched_windows.append(win)

        if not matched_windows:
            return f"I couldn't find an open window for project '{display_label}'."

        closed_titles = []
        for win in matched_windows:
            if _close_window_by_hwnd(win["hwnd"]):
                closed_titles.append(win["title"])

        if not closed_titles:
            return f"Found '{display_label}', but couldn't close its window."
        if len(closed_titles) == 1:
            return f"Closed project '{display_label}' ({closed_titles[0]})."
        return f"Closed {len(closed_titles)} window(s) for project '{display_label}'."

    # No project name given: close active IDE/project window if focused, else front-most IDE window
    fg = get_foreground_window_info()
    if fg and (fg.get("process") or "").lower() in _PROJECT_EDITOR_PROCESSES:
        if _close_window_by_hwnd(fg["hwnd"]):
            return f"Closed project window ({fg.get('title') or fg.get('process')})."

    for win in windows:
        proc_lower = (win.get("process") or "").lower()
        if proc_lower in _PROJECT_EDITOR_PROCESSES and proc_lower != "explorer.exe":
            if _close_window_by_hwnd(win["hwnd"]):
                return f"Closed project window ({win['title']})."

    return "I couldn't find an open project window (like VS Code or Unreal) to close. Tell me the project name if it's in another app."
