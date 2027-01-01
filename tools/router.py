"""
Router for mapping direct voice commands to tool handlers without going through the LLM.
"""

from typing import Any, Optional

# Matchers
from tools.dispatcher import dispatch_tool, resolve_pending_confirmation
from tools.matchers import (
    find_direct_close_request,
    find_direct_application_request,
    find_direct_project_request,
    find_direct_website_request,
    find_direct_youtube_request,
    find_direct_web_search_request,
    find_direct_screen_request,
    find_direct_active_window_vision_request,
    find_direct_ocr_request,
    find_direct_volume_request,
    find_direct_project_file_request,
    find_direct_create_file_request,
    find_direct_note_request,
    find_direct_active_window_request,
    find_direct_system_info_request,
    find_direct_timer_request,
    find_direct_reminder_request,
    find_direct_list_timers_request,
    find_direct_cancel_timer_request,
    find_direct_add_todo_request,
    find_direct_list_todos_request,
    find_direct_delete_todo_request,
    find_direct_complete_todo_request,
    find_direct_media_request,
    find_direct_lock_pc_request,
    find_direct_maintenance_request,
    find_direct_workspace_mode_request,
    find_direct_organize_request,
    find_direct_git_request,
    find_direct_agent_goal_request,
    find_direct_routine_request,
    find_direct_workflow_request,
    find_direct_sleep_pc_request,
    find_direct_app_and_type_request,
)

# Handlers
from tools import (
    open_application,
    request_close_application,
    confirm_close_response,
    set_volume,
    get_volume,
    get_system_info,
    get_active_window,
    open_website,
    youtube_search,
    confirm_browser_action,
    analyze_screen,
    analyze_active_window,
    read_screen_text,
    open_project,
    list_project_files,
    read_project_file,
    create_project_file,
    append_project_note,
    set_timer,
    set_reminder,
    list_active_timers_and_reminders,
    cancel_timer,
    add_todo,
    list_todos,
    delete_todo,
    complete_todo,
    media_play_pause,
    media_next_track,
    media_previous_track,
    media_stop,
    lock_pc,
    sleep_pc,
    empty_recycle_bin,
    clean_temp_files,
    kill_frozen_processes,
    get_disk_space,
    set_workspace_mode,
    organize_folder,
    web_search,
    git_status,
    git_diff,
    git_log,
    git_branch,
    get_daily_briefing,
    get_daily_standup_recap,
    analyze_active_workflow,
    gui_type,
)


def resolve_ui_confirmation(approved: bool) -> Optional[str]:
    """Resolve any pending tool confirmation using UI Allow/Deny action."""
    if resolve_pending_confirmation(approved):
        return None
    answer = "yes" if approved else "no"
    close_res = confirm_close_response(answer)
    if close_res:
        return close_res
    browser_res = confirm_browser_action(answer)
    if browser_res:
        return browser_res
    return None


def route_direct_command(user_text: str, bridge: Any, history: list, memory_context: str, chat_with_llm: Any) -> Optional[str]:
    """
    Attempts to route the user's spoken text directly to a tool, bypassing the LLM.
    Returns the response string if matched, or None if the LLM should handle it.
    """

    # Check for confirmations first
    confirmation_response = confirm_close_response(user_text)
    if confirmation_response:
        print("[CONFIRMATION] Resolving pending close request")
        return confirmation_response

    browser_confirmation_response = confirm_browser_action(user_text)
    if browser_confirmation_response:
        print("[CONFIRMATION] Resolving pending browser action")
        return browser_confirmation_response

    # In gemini_live mode, let Gemini 4 Live invoke tools and speak natively
    # (avoids Kokoro/10-RPD TTS fallback, garbled emoji titles, and missed tab tools).
    from config import LLM_PROVIDER
    if LLM_PROVIDER == "gemini_live":
        return None

    # Evaluate matchers
    if active_window_vision := find_direct_active_window_vision_request(user_text):
        print(f"[DIRECT COMMAND] analyze_active_window({active_window_vision!r})")
        bridge.emit_tool_event("analyze_active_window", "executing", "Inspecting active window")
        return analyze_active_window(active_window_vision)

    if timer_request := find_direct_timer_request(user_text):
        seconds, label = timer_request
        print(f"[DIRECT COMMAND] set_timer({seconds}, {label!r})")
        bridge.emit_tool_event("set_timer", "executing", f"{label} ({seconds}s)")
        return set_timer(seconds, label)

    if reminder_request := find_direct_reminder_request(user_text):
        target_str, message = reminder_request
        print(f"[DIRECT COMMAND] set_reminder({target_str!r}, {message!r})")
        bridge.emit_tool_event("set_reminder", "executing", target_str)
        return set_reminder(target_str, message)

    if find_direct_list_timers_request(user_text):
        print("[DIRECT COMMAND] list_active_timers_and_reminders()")
        bridge.emit_tool_event("list_active_timers_and_reminders", "executing", "Listing timers")
        return list_active_timers_and_reminders()

    if cancel_timer_request := find_direct_cancel_timer_request(user_text):
        print(f"[DIRECT COMMAND] cancel_timer({cancel_timer_request!r})")
        bridge.emit_tool_event("cancel_timer", "executing", cancel_timer_request)
        return cancel_timer(cancel_timer_request)

    if find_direct_active_window_request(user_text):
        print("[DIRECT COMMAND] get_active_window()")
        bridge.emit_tool_event("get_active_window", "executing", "Checking active window")
        return get_active_window()

    if create_file_request := find_direct_create_file_request(user_text):
        filename, content = create_file_request
        print(f"[DIRECT COMMAND] create_project_file({filename!r}, {content!r})")
        bridge.emit_tool_event("create_project_file", "executing", filename)
        return create_project_file(filename, content)

    if note_request := find_direct_note_request(user_text):
        note_name, content = note_request
        print(f"[DIRECT COMMAND] append_project_note({note_name!r}, {content!r})")
        bridge.emit_tool_event("append_project_note", "executing", note_name)
        return append_project_note(note_name, content)

    if project_file_request := find_direct_project_file_request(user_text):
        action, relative_path = project_file_request
        if action == "list":
            print("[DIRECT COMMAND] list_project_files()")
            bridge.emit_tool_event("list_project_files", "executing", "Listing project files")
            return list_project_files()
        else:
            print(f"[DIRECT COMMAND] read_project_file({relative_path!r})")
            bridge.emit_tool_event("read_project_file", "executing", relative_path)
            return read_project_file(relative_path)

    if close_request := find_direct_close_request(user_text):
        print(f"[DIRECT COMMAND] close_application({close_request!r})")
        bridge.emit_confirmation_request(f"Close {close_request}?")
        return request_close_application(close_request)

    if volume_request := find_direct_volume_request(user_text):
        action, level = volume_request
        if action == "get":
            print("[DIRECT COMMAND] get_volume()")
            bridge.emit_tool_event("get_volume", "executing", "Checking volume")
            return get_volume()
        else:
            print(f"[DIRECT COMMAND] set_volume({level})")
            bridge.emit_tool_event("set_volume", "executing", f"Level {level}%")
            return set_volume(level)

    if find_direct_ocr_request(user_text):
        print("[DIRECT COMMAND] read_screen_text()")
        bridge.emit_tool_event("screen_ocr", "executing", "Extracting screen text")
        return read_screen_text()

    if screen_request := find_direct_screen_request(user_text):
        print("[DIRECT COMMAND] analyze_screen()")
        bridge.emit_tool_event("analyze_screen", "executing", screen_request)
        return analyze_screen(screen_request)

    if website := find_direct_website_request(user_text):
        url, browser = website
        print(f"[DIRECT COMMAND] open_website({url!r}, {browser!r})")
        bridge.emit_tool_event("open_website", "executing", url)
        return open_website(url, browser)

    if todo_add := find_direct_add_todo_request(user_text):
        task, due = todo_add
        print(f"[DIRECT COMMAND] add_todo({task!r}, due_date={due!r})")
        bridge.emit_tool_event("add_todo", "executing", task)
        return add_todo(task, due_date=due)

    if todo_filter := find_direct_list_todos_request(user_text):
        print(f"[DIRECT COMMAND] list_todos({todo_filter!r})")
        bridge.emit_tool_event("list_todos", "executing", todo_filter)
        return list_todos(filter_status=todo_filter)

    if todo_del := find_direct_delete_todo_request(user_text):
        print(f"[DIRECT COMMAND] delete_todo({todo_del!r})")
        bridge.emit_tool_event("delete_todo", "executing", todo_del)
        return delete_todo(todo_del)

    if todo_comp := find_direct_complete_todo_request(user_text):
        print(f"[DIRECT COMMAND] complete_todo({todo_comp!r})")
        bridge.emit_tool_event("complete_todo", "executing", todo_comp)
        return complete_todo(todo_comp)

    if youtube_request := find_direct_youtube_request(user_text):
        print(f"[DIRECT COMMAND] youtube_search({youtube_request!r})")
        bridge.emit_tool_event("youtube_search", "executing", youtube_request)
        return youtube_search(youtube_request, play_first=True)

    if media_action := find_direct_media_request(user_text):
        print(f"[DIRECT COMMAND] media_{media_action}()")
        bridge.emit_tool_event("media_control", "executing", media_action)
        if media_action == "play_pause":
            return media_play_pause()
        elif media_action == "next":
            return media_next_track()
        elif media_action == "previous":
            return media_previous_track()
        elif media_action == "stop":
            return media_stop()

    if find_direct_lock_pc_request(user_text):
        print("[DIRECT COMMAND] lock_pc()")
        bridge.emit_tool_event("lock_pc", "executing", "Locking workstation")
        return dispatch_tool("lock_pc", audit=True)

    if find_direct_sleep_pc_request(user_text):
        print("[DIRECT COMMAND] sleep_pc()")
        bridge.emit_tool_event("sleep_pc", "executing", "Putting PC to sleep")
        return dispatch_tool("sleep_pc", audit=True)

    if maint_action := find_direct_maintenance_request(user_text):
        print(f"[DIRECT COMMAND] maintenance_{maint_action}()")
        bridge.emit_tool_event("maintenance", "executing", maint_action)
        if maint_action == "recycle_bin":
            return dispatch_tool("empty_recycle_bin", audit=True)
        elif maint_action == "clean_temp":
            return dispatch_tool("clean_temp_files", audit=True)
        elif maint_action == "kill_frozen":
            return dispatch_tool("kill_frozen_processes", audit=True)
        elif maint_action == "disk_space":
            return dispatch_tool("get_disk_space", audit=True)

    if mode := find_direct_workspace_mode_request(user_text):
        print(f"[DIRECT COMMAND] set_workspace_mode({mode!r})")
        bridge.emit_tool_event("workspace_mode", "executing", mode)
        return dispatch_tool("set_workspace_mode", {"mode": mode}, audit=True)

    if org_target := find_direct_organize_request(user_text):
        print(f"[DIRECT COMMAND] organize_folder({org_target!r})")
        bridge.emit_tool_event("organize_folder", "executing", org_target)
        return dispatch_tool("organize_folder", {"folder_target": org_target}, audit=True)

    if web_search_query := find_direct_web_search_request(user_text):
        print(f"[DIRECT COMMAND] web_search({web_search_query!r})")
        bridge.emit_tool_event("web_search", "executing", web_search_query)
        search_result = web_search(web_search_query)
        history.append({"role": "tool", "content": search_result})
        bridge.emit_state("thinking")
        return chat_with_llm(history, memory_context=memory_context)

    if system_info := find_direct_system_info_request(user_text):
        print(f"[DIRECT COMMAND] get_system_info({system_info!r})")
        bridge.emit_tool_event("get_system_info", "executing", system_info)
        return get_system_info(system_info)

    if project := find_direct_project_request(user_text):
        print(f"[DIRECT COMMAND] open_project({project!r})")
        bridge.emit_tool_event("open_project", "executing", project)
        return open_project(project)

    if app_and_type := find_direct_app_and_type_request(user_text):
        import time as _time
        app_name, text_to_type = app_and_type
        print(f"[DIRECT COMMAND] open_application({app_name!r}) + gui_type({text_to_type!r})")
        bridge.emit_tool_event("open_application", "executing", f"{app_name} -> typing")
        open_application(app_name)
        _time.sleep(0.9)
        gui_type(text_to_type)
        return f"Opened {app_name.title()} and wrote '{text_to_type}'."

    if application := find_direct_application_request(user_text):
        print(f"[DIRECT COMMAND] open_application({application!r})")
        bridge.emit_tool_event("open_application", "executing", application)
        return open_application(application)

    if git_req := find_direct_git_request(user_text):
        tool_name, kwargs = git_req
        print(f"[DIRECT COMMAND] {tool_name}({kwargs})")
        bridge.emit_tool_event(tool_name, "executing", str(kwargs))
        if tool_name == "git_status":
            return git_status(**kwargs)
        elif tool_name == "git_diff":
            return git_diff(**kwargs)
        elif tool_name == "git_log":
            return git_log(**kwargs)
        elif tool_name == "git_branch":
            return git_branch(**kwargs)

    if agent_goal := find_direct_agent_goal_request(user_text):
        print(f"[DIRECT COMMAND] execute_agent_goal({agent_goal!r})")
        from llm.agent import execute_agent_goal
        return execute_agent_goal(agent_goal, bridge=bridge)

    if routine_type := find_direct_routine_request(user_text):
        print(f"[DIRECT COMMAND] routine({routine_type})")
        bridge.emit_tool_event("routine", "executing", routine_type)
        if routine_type == "briefing":
            return get_daily_briefing()
        elif routine_type == "standup":
            return get_daily_standup_recap()

    if find_direct_workflow_request(user_text):
        print("[DIRECT COMMAND] analyze_active_workflow()")
        bridge.emit_tool_event("screen_context", "executing", "workflow")
        return analyze_active_workflow()

    return None
