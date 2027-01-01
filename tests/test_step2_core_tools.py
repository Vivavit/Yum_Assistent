"""Mocked unit tests for Step 2 core tools: research_in_browser, write_in_app, idea_tools, and Lock-In watcher."""

import json
import threading
import types

import pytest


def test_research_in_browser_opens_top_result_and_returns_hint(monkeypatch):
    import tools.web_tools as web_mod
    import tools.browser_tools as browser_mod

    opened = []

    def fake_search(q):
        web_mod._last_search_results = [
            {"title": "OpenAI Skydive", "url": "https://openai.com/skydive", "snippet": "Real-time computer use."}
        ]
        return json.dumps(web_mod._last_search_results)

    monkeypatch.setattr(web_mod, "web_search", fake_search)
    monkeypatch.setattr(browser_mod, "open_website", lambda url: opened.append(url) or f"Opened {url}")

    out = json.loads(web_mod.research_in_browser("Skydive AI"))
    assert opened == ["https://openai.com/skydive"]
    assert out["opened_url"] == "https://openai.com/skydive"
    assert "youtube" in out["next_step_hint"].lower()


def test_write_in_app_streams_chunks_restores_clipboard_and_aborts_on_esc(monkeypatch):
    import tools.windows_hands as wh

    monkeypatch.setattr(wh.os, "name", "nt")
    monkeypatch.setattr(wh, "_find_window", lambda q: {"hwnd": 123, "process": "notepad.exe", "title": "Untitled - Notepad"})
    monkeypatch.setattr(wh, "_focus_hwnd", lambda hwnd: True)
    monkeypatch.setattr(wh.time, "sleep", lambda s: None)

    clip_history = []
    monkeypatch.setattr(wh, "_get_clipboard_text", lambda: "ORIGINAL_CLIP")
    monkeypatch.setattr(wh, "_set_clipboard_text", lambda val: clip_history.append(val))
    pasted = []
    monkeypatch.setattr(wh, "_paste_and_maybe_enter", lambda enter: pasted.append(enter))

    # Normal live write
    monkeypatch.setattr(wh, "_escape_pressed", lambda: False)
    res = wh.write_in_app("Hello world from Yum\nSecond line here", app="notepad")
    assert "Wrote" in res and "notepad" in res.lower()
    assert len(pasted) >= 2
    assert clip_history[-1] == "ORIGINAL_CLIP"

    # Escape abort on 2nd chunk
    clip_history.clear()
    pasted.clear()
    calls = {"n": 0}

    def esc_on_second():
        calls["n"] += 1
        return calls["n"] >= 2

    monkeypatch.setattr(wh, "_escape_pressed", esc_on_second)
    res_abort = wh.write_in_app("one two three four five six seven eight", app="notepad")
    assert "Stopped writing" in res_abort
    assert clip_history[-1] == "ORIGINAL_CLIP"


def test_idea_inbox_crud_and_overlay_chip(tmp_path, monkeypatch):
    import tools.idea_tools as idea_mod

    monkeypatch.setattr(idea_mod, "IDEAS_FILE_PATH", tmp_path / "ideas.json")
    overlays = []
    monkeypatch.setattr(idea_mod, "_flash_saved_chip", lambda topic: overlays.append(topic))

    r1 = idea_mod.save_idea("Open with a 3-second hook", topic="Quiet Morning")
    r2 = idea_mod.save_idea("Compare Skydive vs Yum", topic="YouTube")
    assert "#1" in r1 and "#2" in r2
    assert overlays == ["Quiet Morning", "YouTube"]

    listed = idea_mod.list_ideas("YouTube")
    assert "Skydive" in listed and "Quiet Morning" not in listed

    assert "Deleted idea #1" in idea_mod.delete_idea("1")
    assert len(idea_mod.get_all_ideas_data()) == 1

    assert "Cleared all" in idea_mod.delete_idea("all")
    assert idea_mod.get_all_ideas_data() == []


def test_focus_lock_in_escalation_strict_minimize_and_allow_override(monkeypatch):
    import tools.focus_tools as focus_mod

    overlays = []
    cards = []
    minimized = []
    monkeypatch.setattr(focus_mod, "_emit_focus_overlay", lambda txt, duration_ms=5000: overlays.append(txt))
    monkeypatch.setattr(focus_mod, "_emit_focus_card", lambda title, content, meta=None: cards.append((title, content)))
    monkeypatch.setattr(focus_mod, "_minimize_foreground_window", lambda hwnd=None: minimized.append(hwnd) or True)

    session = {
        "goal": "Quiet Morning script",
        "minutes": 30,
        "strict": True,
        "start_mono": 100.0,
        "end_mono": 1900.0,
        "started_at": "2026-12-21T22:00:00",
        "nudges": 0,
        "allowed_until": {},
        "distracted_kw": None,
        "distracted_since": None,
        "last_nudge_mono": -60.0,
        "escalated_for_streak": False,
        "stop_event": threading.Event(),
    }

    # First sighting at t=100 starts the streak (no immediate nudge)
    assert focus_mod._evaluate_focus_tick(session, "Funny Cats - YouTube - Brave", 100.0, hwnd=999) is None
    # At t=116 (>=15s), gentle nudge fires
    assert focus_mod._evaluate_focus_tick(session, "Funny Cats - YouTube - Brave", 116.0, hwnd=999) == "nudge"
    assert len(overlays) == 1 and minimized == []
    # At t=146 (>=45s), strict mode escalates and minimizes foreground window
    assert focus_mod._evaluate_focus_tick(session, "Funny Cats - YouTube - Brave", 146.0, hwnd=999) == "escalate"
    assert minimized == [999]

    # Allowing youtube temporarily suppresses distraction detection
    with focus_mod._focus_lock:
        focus_mod._active_session = session
    try:
        msg = focus_mod.allow_distraction("youtube", minutes=10)
        assert "Allowed 'youtube'" in msg
        assert focus_mod._evaluate_focus_tick(session, "Funny Cats - YouTube - Brave", 150.0, hwnd=999) is None
    finally:
        with focus_mod._focus_lock:
            focus_mod._active_session = None


def test_write_in_app_opens_new_note_tab_when_editor_already_open(monkeypatch):
    import tools.windows_hands as wh

    monkeypatch.setattr(wh, "_find_window", lambda q: {"hwnd": 456, "process": "notepad.exe", "title": "Draft Note - Notepad"})
    monkeypatch.setattr(wh, "_focus_hwnd", lambda hwnd: True)
    monkeypatch.setattr(wh.time, "sleep", lambda s: None)
    monkeypatch.setattr(wh, "_get_clipboard_text", lambda: "")
    monkeypatch.setattr(wh, "_set_clipboard_text", lambda val: None)
    monkeypatch.setattr(wh, "_paste_and_maybe_enter", lambda enter: None)
    monkeypatch.setattr(wh, "_escape_pressed", lambda: False)

    new_doc_calls = []
    monkeypatch.setattr(wh, "_open_new_document_tab", lambda: new_doc_calls.append(True))

    wh.write_in_app("Title: Formula 1", app="notepad")
    assert len(new_doc_calls) == 1

    # Explicitly continuing in the same note skips Ctrl+N
    wh.write_in_app("Extra line", app="notepad", new_note=False)
    assert len(new_doc_calls) == 1


def test_append_project_note_creates_new_md_files_by_default(tmp_path, monkeypatch):
    import tools.project_tools as pt

    monkeypatch.setattr(pt, "YUM_WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(pt, "YUM_YOUTUBE_DIR", tmp_path / "Youtube")
    monkeypatch.setattr(pt, "is_inside_approved_roots", lambda p: True)
    monkeypatch.setattr(pt, "is_protected_path", lambda p, for_write=False: False)

    r1 = pt.append_project_note("YouTube Script", "Space history content")
    r2 = pt.append_project_note("YouTube Script", "Formula 1 content")

    f1 = tmp_path / "Youtube" / "YouTube_Script.md"
    f2 = tmp_path / "Youtube" / "YouTube_Script_2.md"
    assert f1.is_file() and f2.is_file()
    assert "Space history" in f1.read_text(encoding="utf-8")
    assert "Formula 1" not in f1.read_text(encoding="utf-8")
    assert "Formula 1" in f2.read_text(encoding="utf-8")
    assert "new file" in r1.lower() and "new file" in r2.lower()


def test_close_project_and_close_tab_fallback(monkeypatch):
    import tools.project_tools as pt
    import tools.browser_tools as bt

    closed_hwnds = []
    monkeypatch.setattr(
        "tools.win32_utils.enumerate_visible_windows",
        lambda skip_titles=None, include_process=True: [
            {"hwnd": 101, "title": "Shoe Website - Visual Studio Code", "process": "Code.exe", "pid": 10},
            {"hwnd": 202, "title": "YouTube - Brave", "process": "brave.exe", "pid": 20},
        ],
    )
    monkeypatch.setattr(
        "tools.win32_utils.get_foreground_window_info",
        lambda: {"hwnd": 202, "title": "YouTube - Brave", "process": "brave.exe", "pid": 20},
    )
    monkeypatch.setattr(pt, "_close_window_by_hwnd", lambda hwnd: closed_hwnds.append(hwnd) or True)

    res_proj = pt.close_project("Shoe Website")
    assert "Closed project" in res_proj
    assert closed_hwnds == [101]

    # close_tab() with no index falls back cleanly to active browser hotkey
    fake_bm = types.SimpleNamespace(is_initialized=lambda: False, _is_direct_browser=True, _context=None)
    monkeypatch.setattr(bt, "get_browser_manager", lambda: fake_bm)
    monkeypatch.setattr(bt, "_close_active_browser_tab_hotkey", lambda: "Closed the current tab in brave.")
    assert "Closed the current tab" in bt.close_tab()


def test_media_next_track_youtube_and_system(monkeypatch):
    import tools.windows_tools as wt

    monkeypatch.setattr(wt, "_click_youtube_nav_button", lambda d: True if d == "next" else False)
    assert "next track" in wt.media_next_track().lower()

    monkeypatch.setattr(wt, "_click_youtube_nav_button", lambda d: False)
    monkeypatch.setattr(wt, "_send_youtube_shift_key", lambda vk, combo: True)
    assert "youtube" in wt.media_next_track().lower()


def test_obsidian_vault_tools_create_daily_search_read_open(tmp_path, monkeypatch):
    import tools.obsidian_tools as obs

    (tmp_path / ".obsidian").mkdir()
    monkeypatch.setattr(obs, "OBSIDIAN_VAULT_PATH", tmp_path)
    monkeypatch.setattr(obs, "OBSIDIAN_INBOX_DIR", "00 Inbox")
    monkeypatch.setattr(obs, "OBSIDIAN_DAILY_DIR", "01 Daily")

    opened = []
    monkeypatch.setattr(obs, "_open_obsidian_uri", lambda vault, path: opened.append(path.name) or True)

    r1 = obs.obsidian_create_note("Demo Video Script", "Hook: Imagine a stone structure.", tags="youtube, history")
    r2 = obs.obsidian_create_note("Demo Video Script", "Second draft about ancient ruins.", tags="youtube")

    f1 = tmp_path / "00 Inbox" / "Demo Video Script.md"
    f2 = tmp_path / "00 Inbox" / "Demo Video Script 2.md"
    assert f1.is_file() and f2.is_file()
    assert "youtube" in f1.read_text(encoding="utf-8")
    assert "Second draft" not in f1.read_text(encoding="utf-8")
    assert "Second draft" in f2.read_text(encoding="utf-8")
    assert opened == ["Demo Video Script.md", "Demo Video Script 2.md"]
    assert "opened it in Obsidian" in r1 and "Demo Video Script 2.md" in r2

    daily_res = obs.obsidian_append_daily("Finished Yum Obsidian integration", heading="Progress")
    assert "01 Daily/" in daily_res

    search_res = obs.obsidian_search_notes("Demo Video")
    assert "Demo Video Script.md" in search_res and "Demo Video Script 2.md" in search_res

    read_res = obs.obsidian_read_note("Demo Video Script 2")
    assert "Second draft" in read_res

    open_res = obs.obsidian_open_note("Demo Video Script")
    assert "Opened" in open_res
