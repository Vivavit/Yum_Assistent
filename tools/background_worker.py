"""Background worker threads for Yum so long tasks run without blocking Live voice calls."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

import requests

from config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    YUM_PROJECTS_DIR,
    YUM_YOUTUBE_DIR,
)
from tools.safety import is_inside_approved_roots, is_protected_path, sanitize_folder_name


def _is_safe_write(path: Path) -> bool:
    return not is_protected_path(path, for_write=True) and is_inside_approved_roots(path)
from tools.web_tools import web_search

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _emit_job_card(title: str, content: str, card_type: str = "task") -> None:
    try:
        from server.bridge import get_bridge

        get_bridge().emit_card(title=title[:40], content=content[:320], card_type=card_type)
    except Exception:
        pass


def _call_gemini_text(prompt: str, json_mode: bool = False, timeout: int = 60) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    model = GEMINI_MODEL or "gemini-3.5-flash-lite"
    gen_cfg: Dict[str, Any] = {"temperature": 0.4}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"
    resp = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": GEMINI_API_KEY},
        json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg},
        timeout=timeout,
    )
    resp.raise_for_status()
    candidates = resp.json().get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
    if json_mode and text.startswith("```"):
        text = text.strip("`").lstrip("json").strip()
    return text


def _register_job(kind: str, title: str) -> str:
    job_id = f"job-{uuid.uuid4().hex[:6]}"
    with _jobs_lock:
        _jobs[job_id] = {
            "id": job_id,
            "kind": kind,
            "title": title,
            "status": "running",
            "started_at": time.strftime("%H:%M:%S"),
            "output_path": "",
            "error": "",
        }
    return job_id


def _update_job(job_id: str, **fields: Any) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id].update(fields)


def start_background_research_to_script(topic: str, video_title: str = "") -> str:
    """Research a topic on the web and write a YouTube script into YUM_YOUTUBE_DIR in the background."""
    clean_topic = str(topic or "").strip()
    if not clean_topic:
        return "I need a topic to research."

    folder_name = sanitize_folder_name(video_title or clean_topic)
    target_dir = Path(YUM_YOUTUBE_DIR) / folder_name
    script_path = target_dir / "script.md"
    job_id = _register_job("youtube_script", f"Script: {folder_name}")

    def _run() -> None:
        try:
            search_raw = web_search(clean_topic)
            prompt = (
                f"You are writing a concise, engaging YouTube research brief and video script about: '{clean_topic}'.\n"
                f"Use these web search results:\n{search_raw[:6000]}\n\n"
                "Format cleanly in Markdown with:\n"
                "# Title\n"
                "## Hook (first 15 seconds)\n"
                "## Key Research Findings (with source URLs)\n"
                "## Script Outline & Talking Points\n"
                "## Visual / B-Roll Ideas\n"
                "## Closing CTA\n"
            )
            script_md = _call_gemini_text(prompt, json_mode=False, timeout=60)
            if not _is_safe_write(script_path):
                raise RuntimeError(f"Blocked unsafe write path: {script_path}")
            target_dir.mkdir(parents=True, exist_ok=True)
            script_path.write_text(script_md, encoding="utf-8")
            _update_job(job_id, status="done", output_path=str(script_path))
            _emit_job_card(
                title=f"Script Ready: {folder_name[:22]}",
                content=f"Saved YouTube research & script to:\n{script_path}",
                card_type="task",
            )
            print(f"[BG WORKER] YouTube script ready: {script_path}")
        except Exception as err:
            _update_job(job_id, status="error", error=str(err))
            _emit_job_card(
                title="Script Job Failed",
                content=f"Topic '{clean_topic}': {err}",
                card_type="error",
            )
            print(f"[BG WORKER] YouTube script failed ({job_id}): {err}")

    threading.Thread(target=_run, name=f"yum-bg-{job_id}", daemon=True).start()
    return (
        f"Started researching '{clean_topic}' in the background (job {job_id}). "
        f"I'll save the YouTube script to {script_path} and notify you when it's ready — we can keep chatting!"
    )


def start_background_project(name: str, description: str) -> str:
    """Scaffold a starter project inside YUM_PROJECTS_DIR/<Name> in the background."""
    clean_name = str(name or "").strip()
    clean_desc = str(description or "").strip()
    if not clean_name or not clean_desc:
        return "I need both a project name and a short description of what to build."

    folder_name = sanitize_folder_name(clean_name)
    project_dir = Path(YUM_PROJECTS_DIR) / folder_name
    job_id = _register_job("project_build", f"Project: {folder_name}")

    def _run() -> None:
        try:
            prompt = (
                f"Create a clean, working starter project named '{folder_name}'.\n"
                f"Description: {clean_desc}\n\n"
                "Return ONLY JSON of the form:\n"
                '{"files": [{"path": "relative/filename.ext", "content": "full file text"}]}\n'
                "Keep it compact (2 to 5 files, including README.md). Use clean, runnable code with no placeholders."
            )
            raw = _call_gemini_text(prompt, json_mode=True, timeout=60)
            data = json.loads(raw)
            files: List[Dict[str, Any]] = data.get("files") if isinstance(data, dict) else []
            if not isinstance(files, list) or not files:
                raise RuntimeError("Model returned no files to write.")

            written: List[str] = []
            for entry in files[:8]:
                rel = str(entry.get("path") or "").lstrip("/\\").replace("..", "")
                content = str(entry.get("content") or "")
                if not rel:
                    continue
                full_path = (project_dir / rel).resolve()
                if not str(full_path).startswith(str(project_dir.resolve())):
                    continue
                if not _is_safe_write(full_path):
                    continue
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(content, encoding="utf-8")
                written.append(rel)

            if not written:
                raise RuntimeError("No valid files were written.")

            _update_job(job_id, status="done", output_path=str(project_dir))
            _emit_job_card(
                title=f"Project Ready: {folder_name[:20]}",
                content=f"Created {len(written)} files in:\n{project_dir}\n({', '.join(written[:4])})",
                card_type="task",
            )
            print(f"[BG WORKER] Project ready: {project_dir} ({written})")
        except Exception as err:
            _update_job(job_id, status="error", error=str(err))
            _emit_job_card(
                title="Project Job Failed",
                content=f"Project '{folder_name}': {err}",
                card_type="error",
            )
            print(f"[BG WORKER] Project build failed ({job_id}): {err}")

    threading.Thread(target=_run, name=f"yum-bg-{job_id}", daemon=True).start()
    return (
        f"Started building '{folder_name}' in the background (job {job_id}). "
        f"It'll land in {project_dir} and I'll pop up a card when it's ready!"
    )


def list_background_jobs() -> str:
    """List running and recently finished background jobs."""
    with _jobs_lock:
        items = list(_jobs.values())
    if not items:
        return "No background jobs have been started yet."
    lines = []
    for j in items[-8:]:
        extra = j.get("output_path") or j.get("error") or ""
        lines.append(f"- [{j['status']}] {j['id']} ({j['started_at']}): {j['title']} {('-> ' + extra) if extra else ''}")
    return "\n".join(lines)
