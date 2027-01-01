"""
Audit logging for Yum tool events.
"""

import json
from datetime import datetime
from config import AUDIT_LOG_PATH

TOOL_CATEGORIES = {
    # Web & External Info
    "web_search": "read_only_external",
    "open_search_result": "open_external",
    "research_in_browser": "open_external",
    "get_crypto_price": "read_only_external",
    # Applications & System Info
    "open_application": "open",
    "close_application": "change_requires_confirmation",
    "get_system_info": "read_only",
    "get_active_window": "read_only",
    "set_volume": "change_reversible",
    "get_volume": "read_only",
    # Browser Automation
    "open_website": "open_external",
    "read_page": "read_only_sensitive",
    "find_on_page": "read_only_sensitive",
    "click": "change_requires_confirmation",
    "type_text": "change_requires_confirmation",
    "press_key": "change_reversible",
    "scroll": "change_reversible",
    "wait": "read_only",
    "youtube_search": "open_external",
    "browser_screenshot": "read_only_sensitive",
    "list_tabs": "read_only_sensitive",
    "switch_tab": "change_reversible",
    "close_tab": "change_reversible",
    "new_tab": "change_reversible",
    "dismiss_overlays": "change_reversible",
    "wait_for_download": "read_only_sensitive",
    # Vision & Screen Context
    "analyze_screen": "read_only_sensitive",
    "analyze_active_window": "read_only_sensitive",
    "read_screen_text": "read_only_sensitive",
    "get_screen_work_context": "read_only",
    "analyze_active_workflow": "read_only",
    # Projects & Files
    "open_project": "open",
    "close_project": "change_reversible",
    "run_project": "change_requires_confirmation",
    "list_projects": "read_only",
    "create_new_project": "change_reversible",
    "list_project_files": "read_only_sensitive",
    "read_project_file": "read_only_sensitive",
    "create_project_file": "change_reversible",
    "write_project_file": "change_reversible",
    "create_project_folder": "change_reversible",
    "append_project_note": "change_reversible",
    "obsidian_create_note": "change_reversible",
    "obsidian_append_daily": "change_reversible",
    "obsidian_search_notes": "read_only",
    "obsidian_read_note": "read_only_sensitive",
    "obsidian_open_note": "open",
    "organize_folder": "change_requires_confirmation",
    "search_pc_files": "read_only",
    # Scheduler & Timers
    "set_timer": "change_reversible",
    "set_reminder": "change_reversible",
    "snooze_reminder": "change_reversible",
    "list_active_timers_and_reminders": "read_only",
    "cancel_timer": "change_reversible",
    # To-Do List
    "add_todo": "change_reversible",
    "list_todos": "read_only",
    "complete_todo": "change_reversible",
    "delete_todo": "change_reversible",
    "clear_completed_todos": "change_reversible",
    # Media, Power & Windows Maintenance
    "media_play_pause": "change_reversible",
    "media_next_track": "change_reversible",
    "media_previous_track": "change_reversible",
    "media_stop": "change_reversible",
    "lock_pc": "change_requires_confirmation",
    "sleep_pc": "change_requires_confirmation",
    "set_brightness": "change_reversible",
    "get_brightness": "read_only",
    "empty_recycle_bin": "change_requires_confirmation",
    "clean_temp_files": "change_requires_confirmation",
    "kill_frozen_processes": "change_requires_confirmation",
    "get_disk_space": "read_only",
    # Software Packages
    "search_software": "read_only_external",
    "install_software": "change_requires_confirmation",
    "update_all_software": "change_requires_confirmation",
    # Journal, Routines, Skills & Coaching
    "add_journal_entry": "change_reversible",
    "read_recent_journal": "read_only",
    "get_daily_briefing": "read_only",
    "get_daily_standup_recap": "read_only",
    "get_routine": "read_only",
    "save_routine": "change_reversible",
    "save_skill": "change_reversible",
    "list_skills": "read_only",
    "forget_skill": "change_reversible",
    "start_focus": "change_reversible",
    "stop_focus": "change_reversible",
    "get_focus_status": "read_only",
    "allow_distraction": "change_reversible",
    "save_idea": "change_reversible",
    "list_ideas": "read_only",
    "delete_idea": "change_reversible",
    "remember_commitment": "change_reversible",
    "list_commitments": "read_only",
    "update_commitment": "change_reversible",
    "set_goal_plan": "change_reversible",
    "update_plan_progress": "change_reversible",
    "review_my_progress": "read_only",
    "set_mood": "change_reversible",
    "get_now_playing": "read_only",
    # Background Workers
    "start_background_research_to_script": "change_reversible",
    "start_background_project": "change_reversible",
    "list_background_jobs": "read_only",
    # GUI, Windows Hands & Overlay
    "gui_click": "change_reversible",
    "gui_type": "change_reversible",
    "gui_hotkey": "change_reversible",
    "set_workspace_mode": "change_reversible",
    "list_windows": "read_only",
    "focus_window": "change_reversible",
    "type_in_app": "change_reversible",
    "write_in_app": "change_reversible",
    "overlay_draw_box": "change_reversible",
    "overlay_draw_arrow": "change_reversible",
    "overlay_draw_text": "change_reversible",
    "overlay_point_at": "change_reversible",
    "overlay_explain": "change_reversible",
    "overlay_clear": "change_reversible",
    # Terminal, Git & Autonomous Agent
    "run_terminal_command": "change_requires_confirmation",
    "git_status": "read_only",
    "git_diff": "read_only",
    "git_log": "read_only",
    "git_commit": "change_requires_confirmation",
    "git_branch": "change_reversible",
    "execute_agent_goal": "change_reversible",
}


def audit_tool_event(tool_name: str, arguments: dict, result: str = "") -> None:
    """Append a sanitized tool event to the local audit log."""
    if not isinstance(arguments, dict):
        arguments = {"info": str(arguments)}
    safe_arguments = {
        key: value
        for key, value in arguments.items()
        if key not in {"password", "token", "secret", "content"}
    }
    event = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "tool": tool_name,
        "category": TOOL_CATEGORIES.get(tool_name, "unknown"),
        "arguments": safe_arguments,
        "result": str(result)[:500],
    }
    try:
        with AUDIT_LOG_PATH.open("a", encoding="utf-8") as audit_file:
            audit_file.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError as error:
        print(f"Audit log warning: {error}")
