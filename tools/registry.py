"""
Tool registry and function schemas for Yum assistant.
"""

from config import PROJECTS, CLOSEABLE_PROCESSES
from tools.audit import TOOL_CATEGORIES, audit_tool_event
from tools.dispatcher import dispatch_tool, make_guarded_handler
from tools.web_tools import get_crypto_price, open_search_result, research_in_browser, web_search
from tools.system_tools import (
    open_application,
    request_close_application,
    get_system_info,
    get_active_window,
    set_volume,
    get_volume,
)
from tools.project_tools import (
    open_project,
    close_project,
    run_project,
    list_projects,
    create_new_project,
    list_project_files,
    read_project_file,
    create_project_file,
    write_project_file,
    create_project_folder,
    append_project_note,
)
from tools.vision_tools import (
    analyze_screen,
    analyze_active_window,
    read_screen_text,
)
from tools.scheduler_tools import (
    set_timer,
    set_reminder,
    snooze_reminder,
    list_active_timers_and_reminders,
    cancel_timer,
)
from tools.todo_tools import (
    add_todo,
    list_todos,
    complete_todo,
    delete_todo,
    clear_completed_todos,
)
from tools.windows_tools import (
    media_play_pause,
    media_next_track,
    media_previous_track,
    media_stop,
    lock_pc,
    sleep_pc,
    set_brightness,
    get_brightness,
    empty_recycle_bin,
    clean_temp_files,
    kill_frozen_processes,
    get_disk_space,
)
from tools.package_tools import (
    search_software,
    install_software,
    update_all_software,
)
from tools.file_superpowers import (
    organize_folder,
    search_pc_files,
)
from tools.journal_tools import (
    add_journal_entry,
    read_recent_journal,
)
from tools.gui_tools import (
    gui_click,
    gui_type,
    gui_hotkey,
    set_workspace_mode,
)
from tools.terminal_tools import run_terminal_command
from tools.git_tools import (
    git_status,
    git_diff,
    git_log,
    git_commit,
    git_branch,
)
from tools.routine_tools import (
    forget_skill,
    get_daily_briefing,
    get_daily_standup_recap,
    get_routine,
    list_skills,
    save_routine,
    save_skill,
)
from tools.focus_tools import allow_distraction, get_focus_status, start_focus, stop_focus
from tools.idea_tools import delete_idea, list_ideas, save_idea
from tools.secondbrain_tools import list_commitments, remember_commitment, update_commitment
from tools.background_worker import (
    list_background_jobs,
    start_background_project,
    start_background_research_to_script,
)
from tools.proactive_screen import get_screen_work_context, analyze_active_workflow
from tools.browser_tools import (
    open_website,
    read_page,
    find_on_page,
    click,
    type_text,
    press_key,
    scroll,
    wait,
    youtube_search,
    browser_screenshot,
    list_tabs,
    switch_tab,
    close_tab,
    new_tab,
    dismiss_overlays,
    wait_for_download,
)
from tools.overlay_tools import (
    overlay_draw_box,
    overlay_draw_arrow,
    overlay_draw_text,
    overlay_point_at,
    overlay_explain,
    overlay_clear,
)
from tools.coach_tools import (
    set_goal_plan,
    update_plan_progress,
    review_my_progress,
    set_mood,
    get_now_playing,
)
from tools.windows_hands import (
    list_windows,
    focus_window,
    type_in_app,
    write_in_app,
)
from tools.obsidian_tools import (
    obsidian_create_note,
    obsidian_append_daily,
    obsidian_search_notes,
    obsidian_read_note,
    obsidian_open_note,
)


# ============================================================
# TOOL DEFINITIONS (OpenAI / Ollama Function Schemas)
# ============================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the web for current information, "
                "news, recent events, or facts that require "
                "online information."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_application",
            "description": (
                "Actually launch a Windows application on "
                "the user's computer. "
                "You MUST call this tool when the user asks "
                "you to open, launch, or start Chrome, "
                "File Explorer, Notepad, Calculator, or VS Code. "
                "Do not merely tell the user that you are opening it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": (
                            "The installed application name to launch. "
                            "Use a name, never a path or command."
                        ),
                    }
                },
                "required": ["application"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_project",
            "description": (
                "Open the approved Yum project folder in Visual Studio Code. "
                "Use this when the user asks to open their project."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project": {
                        "type": "string",
                        "enum": list(PROJECTS),
                        "description": "The approved project name to open.",
                    }
                },
                "required": ["project"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_project",
            "description": (
                "Close an open project window (such as VS Code, Unreal Editor, or File Explorer) "
                "by project name, or close the currently active/front-most project IDE window if no name is given."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project": {
                        "type": "string",
                        "description": "Optional project name or folder name to close. Leave empty to close the active project window.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": (
                "Read the current time, date, battery status, memory usage, "
                "or computer name. This tool does not change anything."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "info_type": {
                        "type": "string",
                        "enum": ["time", "date", "battery", "memory", "computer"],
                        "description": "The approved system information to read.",
                    }
                },
                "required": ["info_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_active_window",
            "description": "Read the title and process of the currently focused window.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_website",
            "description": (
                "Open a normal HTTP or HTTPS website in Brave or Chrome. "
                "Use Brave by default unless the user specifically requests Chrome."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The HTTP or HTTPS website address to open.",
                    },
                    "browser": {
                        "type": "string",
                        "enum": ["brave", "chrome"],
                        "description": "The approved browser to use; default is brave.",
                    },
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_page",
            "description": (
                "Read the currently opened webpage in Yum's browser. "
                "Returns structured content: title, URL, headings, links, buttons, forms, and visible text. "
                "Use this after open_website to understand the page."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_on_page",
            "description": (
                "Find specific text or information on the currently opened webpage. "
                "Use when you need to locate something like a price, name, or button."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The text to search for on the current page.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "click",
            "description": (
                "Click a button, link, or other clickable element on the current webpage. "
                "Provide the visible text, link text, or accessible name. "
                "Requires user confirmation for consequential actions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "The visible text, link text, or label of the element to click.",
                    }
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": (
                "Enter text into an input field, search box, or form field on the current webpage. "
                "Provide the field's label, placeholder, or accessible name and the text to enter."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "The label, placeholder, or name of the input field.",
                    },
                    "text": {
                        "type": "string",
                        "description": "The text to type into the field.",
                    }
                },
                "required": ["target", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": (
                "Press a keyboard key on the current webpage. "
                "Use for Enter, Escape, Tab, arrow keys, etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "The key to press (e.g., Enter, Escape, Tab, ArrowDown).",
                    }
                },
                "required": ["key"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scroll",
            "description": (
                "Scroll the current webpage up or down. "
                "Use to reveal more content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {
                        "type": "string",
                        "enum": ["up", "down"],
                        "description": "Scroll direction.",
                    },
                    "amount": {
                        "type": "integer",
                        "minimum": 100,
                        "maximum": 5000,
                        "description": "Pixels to scroll (default 500).",
                    }
                },
                "required": ["direction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wait",
            "description": (
                "Wait for a specified number of seconds for dynamic content to load. "
                "Use when a page needs time to render JavaScript content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "seconds": {
                        "type": "number",
                        "minimum": 0.1,
                        "maximum": 30,
                        "description": "Seconds to wait (max 30).",
                    }
                },
                "required": ["seconds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_search",
            "description": (
                "Search YouTube and optionally play a video. You MUST use this tool instead of chaining "
                "open_website, type_text, press_key, and click for all YouTube-related requests. "
                "Returns a list of top results or plays the selected video."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query for YouTube.",
                    },
                    "play_first": {
                        "type": "boolean",
                        "description": "If true, play the video at index. If false, return top 5 results.",
                        "default": True,
                    },
                    "index": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 5,
                        "description": "Which result to play (1-5, default 1).",
                        "default": 1,
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser_screenshot",
            "description": "Capture a screenshot of the currently active browser page.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tabs",
            "description": (
                "List all open browser tabs with their index, title, and URL. "
                "Use to see what tabs are open before switching or closing."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "switch_tab",
            "description": (
                "Switch to a different browser tab by its index. "
                "Use list_tabs first to see available tabs."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "index": {
                        "type": "integer",
                        "description": "The index of the tab to switch to.",
                    }
                },
                "required": ["index"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_tab",
            "description": (
                "Close a browser tab. Omit index to immediately close the current active browser tab "
                "(works in Brave, Chrome, Edge, Firefox, or Yum's browser), or pass a specific tab index."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "index": {
                        "type": "integer",
                        "description": "Optional tab index to close. Omit to close the current active tab.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "new_tab",
            "description": (
                "Open a new blank browser tab. "
                "Limited to 10 tabs maximum."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dismiss_overlays",
            "description": (
                "Dismiss cookie banners, GDPR notices, YouTube consent dialogs, "
                "and other common overlays on the current page."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wait_for_download",
            "description": (
                "Wait for a file download to complete after clicking a download link. "
                "Returns the local file path where the download was saved."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "timeout": {
                        "type": "integer",
                        "description": "Maximum milliseconds to wait (default 60000).",
                        "default": 60000,
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_screen",
            "description": (
                "Capture the current primary screen and describe what is visible. "
                "Use only for direct screen-understanding questions. This is read-only."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "What to look for in the screenshot.",
                    }
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_screen_text",
            "description": (
                "Extract visible text from the current primary screen using local OCR. "
                "This is read-only and returns at most 6000 characters."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": (
                "Set the default Windows speaker volume from 0 to 100 percent. "
                "This is reversible and affects only the output volume."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100,
                        "description": "The output volume percentage.",
                    }
                },
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_volume",
            "description": "Read the current default Windows speaker volume.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_application",
            "description": (
                "Request to close an approved user application. Always ask for yes or no "
                "confirmation before closing it. Never close File Explorer or system processes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "enum": list(CLOSEABLE_PROCESSES),
                        "description": "The approved user application to close.",
                    }
                },
                "required": ["application"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_project_files",
            "description": "List up to 200 files in the project folder or any absolute directory path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subfolder": {
                        "type": "string",
                        "description": "Optional relative path or absolute path to list. Leave empty for root.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_project_file",
            "description": "Read the contents of a text file. You can provide an absolute path to read any file on the PC, or a relative path for the project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "relative_path": {
                        "type": "string",
                        "description": "The file path (absolute or relative) to read.",
                    }
                },
                "required": ["relative_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_project_file",
            "description": "Create a new text file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "relative_path": {
                        "type": "string",
                        "description": "Relative path and filename inside the project, e.g. 'notes/ideas.txt' or 'todo.md'.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write into the new file.",
                    },
                },
                "required": ["relative_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_project_file",
            "description": (
                "Write or append text content to an existing or new file in the project."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "relative_path": {
                        "type": "string",
                        "description": "Relative path inside the project.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write.",
                    },
                    "mode": {
                        "type": "string",
                        "enum": ["write", "append"],
                        "description": "Mode: 'write' to overwrite, or 'append' to add to existing file.",
                    },
                },
                "required": ["relative_path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_project_folder",
            "description": "Create a new folder or directory inside the project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "relative_path": {
                        "type": "string",
                        "description": "Folder path to create, e.g. 'notes' or 'drafts'.",
                    },
                },
                "required": ["relative_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_project_note",
            "description": (
                "Save a note, script, or document to a NEW .md file in Youtube/ or Notes/ by default "
                "(never overwrites or mixes with an existing note unless new_file=false is explicitly passed)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "note_name": {
                        "type": "string",
                        "description": "Descriptive title/filename for the note or script (e.g. 'Angkor_Wat_Script', 'Formula_1_Script', 'meeting_notes').",
                    },
                    "note_content": {
                        "type": "string",
                        "description": "The full markdown note or script content to save.",
                    },
                    "new_file": {
                        "type": "boolean",
                        "description": "Create a brand-new .md file (default true). Set false only if the user explicitly asks to append to an existing note.",
                    },
                },
                "required": ["note_name", "note_content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_timer",
            "description": "Set a countdown timer for a number of seconds with an optional label.",
            "parameters": {
                "type": "object",
                "properties": {
                    "seconds": {
                        "type": "integer",
                        "description": "Duration in seconds (e.g. 300 for 5 minutes, 60 for 1 minute).",
                    },
                    "label": {
                        "type": "string",
                        "description": "Optional label or purpose of the timer (e.g. 'tea', 'study', 'focus').",
                    },
                },
                "required": ["seconds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_reminder",
            "description": "Schedule a voice and notification reminder for a relative or specific time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_time_str": {
                        "type": "string",
                        "description": "Target time expression, such as 'in 20 minutes', 'in 1 hour', or 'at 4:30 pm'.",
                    },
                    "message": {
                        "type": "string",
                        "description": "What to remind the user to do.",
                    },
                },
                "required": ["target_time_str", "message"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_active_timers_and_reminders",
            "description": "List all active countdown timers and pending reminders.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_timer",
            "description": "Cancel an active timer or reminder by label or cancel all.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Label of the timer to cancel, or 'all' to cancel all active timers.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_active_window",
            "description": "Capture only the currently focused application window (e.g. VS Code, browser, terminal) and analyze it with the vision model.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "What to inspect, diagnose, or explain in the active window (e.g. 'Explain this error' or 'What's wrong with this code?').",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_todo",
            "description": "Add a task or to-do item to the user's persistent to-do list so it is remembered.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": "The task to do (e.g. 'train the machine learning model', 'finish coding project', 'clean desk').",
                    },
                    "due_date": {
                        "type": "string",
                        "description": "When the task is due (e.g. 'today', 'tomorrow', 'next week', 'Friday'). Defaults to 'today'.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "normal", "high"],
                        "description": "Priority level of the task.",
                    },
                },
                "required": ["task"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_todos",
            "description": "List the user's current tasks and to-do items.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filter_status": {
                        "type": "string",
                        "enum": ["pending", "completed", "all", "today", "tomorrow"],
                        "description": "Filter by task status or date. Defaults to 'pending'.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_todo",
            "description": "Mark a task on the to-do list as completed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_identifier": {
                        "type": "string",
                        "description": "The task number (e.g. '1', '2') or keyword from the task title.",
                    },
                },
                "required": ["task_identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_todo",
            "description": "Delete a task from the to-do list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_identifier": {
                        "type": "string",
                        "description": "The task number or keyword from the task title.",
                    },
                },
                "required": ["task_identifier"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clear_completed_todos",
            "description": "Remove all finished/completed items from the to-do list.",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_play_pause",
            "description": "Toggle media Play/Pause for Spotify, YouTube, VLC, or active media player.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_next_track",
            "description": "Skip to the next song or track in the media player.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_previous_track",
            "description": "Replay or go to previous song in the media player.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_pc",
            "description": "Immediately lock the Windows workstation / computer.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sleep_pc",
            "description": "Put the computer to sleep / suspend.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_brightness",
            "description": "Set monitor screen brightness level from 1 to 100 percent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "description": "Target brightness level (1-100)."},
                },
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_brightness",
            "description": "Get current monitor screen brightness percentage.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "empty_recycle_bin",
            "description": "Empty the Windows Recycle Bin to free up disk space.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clean_temp_files",
            "description": "Safely clean up temporary junk files from Windows temp directories.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kill_frozen_processes",
            "description": "Detect and terminate any frozen or non-responsive Windows applications.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_disk_space",
            "description": "Check free and total storage space on drives C: and D:.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_software",
            "description": "Search for software and apps available to install via winget.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "App name or keyword (e.g. 'vlc', 'blender', 'git')."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "install_software",
            "description": "Install an application using Windows Package Manager (winget) silently in background.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Application name or ID to install."},
                },
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_all_software",
            "description": "Upgrade all outdated Windows software using winget.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "organize_folder",
            "description": "Organize messy folder (e.g. 'downloads' or 'desktop') into subfolders by file type.",
            "parameters": {
                "type": "object",
                "properties": {
                    "folder_target": {"type": "string", "description": "'downloads', 'desktop', or custom path."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_pc_files",
            "description": "Search for files by name across the PC drives (C:, D:).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "File name or keyword to search for."},
                    "drive": {"type": "string", "description": "Drive letter ('d', 'c', or 'all'). Default 'd'."},
                    "max_results": {"type": "integer", "description": "Maximum number of results to return."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_journal_entry",
            "description": "Log a thought, daily reflection, or mood check-in into the personal journal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "What to write in the journal."},
                    "mood": {"type": "string", "description": "Current mood ('great', 'good', 'neutral', 'tired', 'frustrated')."},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_recent_journal",
            "description": "Read the most recent entries from the personal journal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "Number of recent entries to read."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gui_click",
            "description": "Simulate a native mouse click at screen pixel coordinates (X, Y).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "Screen pixel X coordinate."},
                    "y": {"type": "integer", "description": "Screen pixel Y coordinate."},
                    "button": {"type": "string", "enum": ["left", "right", "middle"], "description": "Mouse button."},
                    "double_click": {"type": "boolean", "description": "Whether to double click."},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gui_type",
            "description": "Type text into the currently active/focused window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to type."},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gui_hotkey",
            "description": "Simulate keyboard shortcut keys (e.g. ['ctrl', 's'] or ['alt', 'tab']).",
            "parameters": {
                "type": "object",
                "properties": {
                    "keys": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of key names to press together.",
                    },
                },
                "required": ["keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_workspace_mode",
            "description": "Switch entire PC workspace environment preset ('coding', 'focus', 'gaming').",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["coding", "focus", "gaming"], "description": "Workspace preset mode."},
                },
                "required": ["mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_terminal_command",
            "description": "Execute a terminal command (PowerShell on Windows, bash/sh on Linux) in project directory. E.g. run pytest, python, npm, pip, ls/dir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The command line string to run."},
                    "cwd": {"type": "string", "description": "Working directory or project alias (optional)."},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 45)."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_status",
            "description": "Check current Git branch and changed/untracked files in project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Project alias or path (optional)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_diff",
            "description": "View git code diffs for unstaged or staged changes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Project alias or path (optional)."},
                    "staged": {"type": "boolean", "description": "Whether to view staged changes (default false)."},
                    "file_path": {"type": "string", "description": "Optional specific file to diff."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_log",
            "description": "Show recent commit history (hash, author, date, and commit message).",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Project alias or path (optional)."},
                    "max_commits": {"type": "integer", "description": "Number of recent commits (default 5)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_commit",
            "description": "Stage changes and create a Git commit with a descriptive message.",
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "Commit message."},
                    "project_name": {"type": "string", "description": "Project alias or path (optional)."},
                    "add_all": {"type": "boolean", "description": "Whether to stage all changes before commit (default true)."},
                },
                "required": ["message"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_branch",
            "description": "List branches or switch/create a new git branch.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Project alias or path (optional)."},
                    "branch_name": {"type": "string", "description": "Branch to switch to or create (omit to list branches)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_daily_briefing",
            "description": "Get an intelligent daily morning briefing including local weather, pending to-do priorities, and recent reflections.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_daily_standup_recap",
            "description": "Get an end-of-day standup recap summarizing code commits, completed tasks, and to-do status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_routine",
            "description": "Retrieve a saved workspace or workflow routine (e.g. 'coding', 'youtube', 'unreal'), or omit name to list all routines.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Optional routine name (e.g. 'coding', 'youtube', 'unreal'). Omit to list all routines."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_routine",
            "description": "Save or update a recurring workspace or workflow routine with its apps and optional notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Routine name (e.g. 'coding', 'youtube', 'unreal')."},
                    "apps": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of apps or targets for this routine.",
                    },
                    "notes": {"type": "string", "description": "Optional notes or context for the routine."},
                },
                "required": ["name", "apps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_focus",
            "description": "Start a timed focus / lock-in session that watches the active window locally and nudges (or minimizes in strict mode) if you drift to distracting sites/apps.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "What the user is focusing on (e.g. 'Quiet Morning script')."},
                    "minutes": {"type": "integer", "description": "Focus duration in minutes (1..240, default 25)."},
                    "strict": {"type": "boolean", "description": "If true, minimize distracting windows after 45s (default false)."},
                },
                "required": ["goal"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_focus",
            "description": "Stop the active focus session and log elapsed time.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_focus_status",
            "description": "Check the active focus session goal and time remaining.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_commitment",
            "description": "Save a casual promise, intention, or follow-up the user mentions (e.g. 'send John the build tomorrow').",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "What the user committed to do."},
                    "due": {"type": "string", "description": "Optional rough timing (e.g. 'tomorrow', 'Friday')."},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_commitments",
            "description": "List saved open (or all) commitments and follow-ups.",
            "parameters": {
                "type": "object",
                "properties": {
                    "include_done": {"type": "boolean", "description": "Include completed/dropped items (default false)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_commitment",
            "description": "Update a commitment's status ('open', 'done', or 'dropped') by ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "commitment_id": {"type": "integer", "description": "ID from list_commitments."},
                    "status": {"type": "string", "enum": ["open", "done", "dropped"], "description": "New status (default 'done')."},
                },
                "required": ["commitment_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "snooze_reminder",
            "description": "Snooze an active or just-triggered reminder by a number of minutes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "minutes": {"type": "integer", "description": "Minutes to snooze (1..240, default 15)."},
                    "query": {"type": "string", "description": "Optional keyword matching the reminder message."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_skill",
            "description": "Learn or update a reusable skill/workflow directly in F:\\Yum\\skills.md.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Short skill name."},
                    "instructions": {"type": "string", "description": "How Yum should perform this skill."},
                },
                "required": ["name", "instructions"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_skills",
            "description": "List all saved reusable skills in F:\\Yum\\skills.md.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_skill",
            "description": "Remove a saved skill by name from F:\\Yum\\skills.md.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the skill to remove."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_search_result",
            "description": "Open the 1-based result from the most recent web_search in the user's browser (use when they say 'open the first one' or 'open that article').",
            "parameters": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer", "description": "1-based result number from the last web_search (default 1)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_crypto_price",
            "description": "Get the LIVE current USD price, 24h change, and market cap of a cryptocurrency (e.g. 'bitcoin', 'btc', 'ethereum', 'solana'). Always use this instead of web_search for crypto prices!",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Coin name or ticker (e.g. 'bitcoin', 'btc', 'eth', 'sol')."},
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_background_research_to_script",
            "description": "Research a topic on the web and write a full YouTube script in F:\\Yum\\Youtube in the background so you can keep chatting.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Topic to research."},
                    "video_title": {"type": "string", "description": "Optional readable folder/video title."},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_background_project",
            "description": "Scaffold a multi-file starter project inside F:\\Yum\\Project\\<Name> in the background so you can keep chatting.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Readable project name (e.g. 'Shoe Website')."},
                    "description": {"type": "string", "description": "Short description of what to build."},
                },
                "required": ["name", "description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_background_jobs",
            "description": "Check the status and output paths of running or recently completed background research/project jobs.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_active_workflow",
            "description": "Check what window or application is currently active on screen and summarize user workflow context.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_stop",
            "description": "Stop active media playback on the system.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_screen_work_context",
            "description": "Detect the user's current workflow category, active window title, and process name.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_draw_box",
            "description": (
                "Draw a highlighted bounding box on the screen overlay at exact pixel coordinates. "
                "Prefer overlay_point_at when pointing at a visible object on screen."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "Left X pixel coordinate."},
                    "y": {"type": "integer", "description": "Top Y pixel coordinate."},
                    "width": {"type": "integer", "description": "Box width in pixels."},
                    "height": {"type": "integer", "description": "Box height in pixels."},
                    "label": {"type": "string", "description": "Optional caption label."},
                    "color": {"type": "string", "description": "Hex border color (default '#ffffff')."},
                    "duration_seconds": {"type": "integer", "description": "Display duration in seconds (default 12)."},
                },
                "required": ["x", "y", "width", "height"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_point_at",
            "description": (
                "Locate one or ALL matching visible UI elements or objects on screen in a single call and highlight them with crisp boxes. "
                "Always call this directly when asked to circle, box, or point at something (do NOT call analyze_screen first). "
                "Pass plural targets like 'all white cats' to highlight multiple matches at once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "Description of the visible element or object on screen to highlight."},
                    "label": {"type": "string", "description": "Optional caption label (defaults to target)."},
                    "style": {"type": "string", "enum": ["box", "spotlight", "highlight", "underline", "strike", "circle"], "description": "Visual mark style (default 'box'; use 'spotlight' to dim the rest of the screen, 'highlight' for marker pen)."},
                    "duration_seconds": {"type": "integer", "description": "Display duration in seconds (default 12)."},
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_draw_arrow",
            "description": "Draw an arrow on the screen overlay pointing from (x1, y1) to (x2, y2).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x1": {"type": "integer", "description": "Start X pixel coordinate."},
                    "y1": {"type": "integer", "description": "Start Y pixel coordinate."},
                    "x2": {"type": "integer", "description": "Target arrowhead X pixel coordinate."},
                    "y2": {"type": "integer", "description": "Target arrowhead Y pixel coordinate."},
                    "label": {"type": "string", "description": "Optional caption label."},
                    "color": {"type": "string", "description": "Hex arrow color (default '#f59e0b')."},
                    "duration_seconds": {"type": "integer", "description": "Display duration in seconds (default 12)."},
                },
                "required": ["x1", "y1", "x2", "y2"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_draw_text",
            "description": "Draw a floating text annotation on the screen overlay at (x, y).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "X pixel coordinate."},
                    "y": {"type": "integer", "description": "Y pixel coordinate."},
                    "text": {"type": "string", "description": "Text to display."},
                    "color": {"type": "string", "description": "Hex text color (default '#ffffff')."},
                    "duration_seconds": {"type": "integer", "description": "Display duration in seconds (default 12)."},
                },
                "required": ["x", "y", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_clear",
            "description": "Clear all active annotations and visual explanation panels from the screen overlay.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overlay_explain",
            "description": (
                "Sketch a sleek visual diagram, real-world photo, or multi-beat animated explanation right beside the user's active window. "
                "Pick the BEST visual kind for the topic: 'photo' (query + optional labels) for real-world objects, animals, landmarks, or anatomy; "
                "'flow' (nodes + links) for how something works/architecture; 'mindmap' (title + branch items) for concepts/topics/parts; "
                "'timeline' (events) for history/roadmaps; 'table' (columns + rows) for comparisons; 'bars' (bars=[{label, value}]) for numbers/metrics; "
                "'model3d' (parts) for interactive 3D geometry/planets/black holes; or 'card' (text/items) for a short summary. "
                "Use 'beats' for step-by-step multi-stage animated explanations, and do NOT default to steps/list unless asked for a checklist or numbered steps."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["card", "steps", "flow", "mindmap", "table", "bars", "timeline", "model3d", "photo", "graph", "sources", "clip", "map"]},
                    "title": {"type": "string", "description": "Short clear heading for the visual."},
                    "say": {"type": "string", "description": "Optional short 1-line bottom caption shown while sketching."},
                    "text": {"type": "string", "description": "Short prose paragraph for 'card' or 'photo' explanations."},
                    "query": {"type": "string", "description": "Wikipedia/image topic query when kind='photo' (e.g. 'Monarch butterfly', 'Human heart')."},
                    "image_url": {"type": "string", "description": "Optional direct http/https image URL when kind='photo'."},
                    "labels": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "Optional callout pointers [{text, x, y}] with normalized 0..1 coordinates on a 'photo'.",
                    },
                    "beats": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "Optional step-by-step animated beats, e.g. [{say:'First...', kind:'photo', query:'...'}, {say:'Next...', kind:'flow', nodes:[...], links:[...]}]. Use 2-4 beats when explaining how something works step by step!",
                    },
                    "items": {"type": "array", "items": {"type": "string"}, "description": "Bullets for card/steps or branch labels for mindmap."},
                    "nodes": {"type": "array", "items": {"type": "object"}, "description": "Flow nodes: [{id, label}]."},
                    "links": {"type": "array", "items": {"type": "object"}, "description": "Flow links: [{from, to, label}]."},
                    "columns": {"type": "array", "items": {"type": "string"}, "description": "Table column headers."},
                    "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}, "description": "Table rows matching columns."},
                    "bars": {"type": "array", "items": {"type": "object"}, "description": "Bar chart items: [{label, value}]."},
                    "events": {"type": "array", "items": {"type": "object"}, "description": "Timeline events: [{when, text}]."},
                    "parts": {"type": "array", "items": {"type": "object"}, "description": "3D model parts: [{shape: 'sphere'|'torus'|'box'|'cylinder'|'cone', at:[x,y,z], size:[w,h,d], rot:[rx,ry,rz], label, motion:{do:'spin'|'orbit'|'slide'|'pulse', axis:'y'}}]."},
                    "plots": {"type": "array", "items": {"type": "object"}, "description": "Line graph plots for kind='graph': [{label, points:[[x,y],...]}]."},
                    "dots": {"type": "array", "items": {"type": "object"}, "description": "Scatter dots for kind='graph': [{x, y, label}]."},
                    "x_range": {"type": "array", "items": {"type": "number"}, "description": "Optional [min, max] X axis range for kind='graph'."},
                    "y_range": {"type": "array", "items": {"type": "number"}, "description": "Optional [min, max] Y axis range for kind='graph'."},
                    "sources": {"type": "array", "items": {"type": "object"}, "description": "Citations for kind='sources': [{title, url, domain}]."},
                    "view": {"type": "array", "items": {"type": "number"}, "description": "Optional map bounds [west, south, east, north] for kind='map'."},
                    "pins": {"type": "array", "items": {"type": "object"}, "description": "Map pins for kind='map': [{name, lon, lat}]."},
                    "routes": {"type": "array", "items": {"type": "object"}, "description": "Map routes for kind='map': [{from, to}]."},
                    "accent": {"type": "string", "description": "Optional hex color accent (e.g. '#38bdf8', '#a78bfa', '#34d399')."},
                    "place": {"type": "string", "enum": ["beside", "right", "center"], "description": "Placement (default 'beside')."},
                    "duration_seconds": {"type": "integer", "description": "Seconds to keep on screen (5..120, default 45)."},
                },
                "required": ["kind", "title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_goal_plan",
            "description": "Create a structured multi-step goal or study plan for the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Title of the goal or plan."},
                    "steps": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Ordered list of actionable steps.",
                    },
                    "mood": {"type": "string", "description": "Optional user mood context."},
                },
                "required": ["title", "steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_plan_progress",
            "description": "Update the status of a specific step in an active goal plan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal_title": {"type": "string", "description": "Title of the goal plan."},
                    "step_index": {"type": "integer", "description": "Step index to update."},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "in_progress", "done"],
                        "description": "New status for the step (default 'done').",
                    },
                    "note": {"type": "string", "description": "Optional progress note."},
                },
                "required": ["goal_title", "step_index"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "review_my_progress",
            "description": "Summarize the user's active goal plans, completed steps, and recent mood.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_mood",
            "description": "Log the user's current mood or energy level with an optional note.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mood": {"type": "string", "description": "Current mood or energy label."},
                    "note": {"type": "string", "description": "Optional context note."},
                },
                "required": ["mood"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_now_playing",
            "description": "Get the currently playing media track title and artist on the system.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_new_project",
            "description": (
                "Create a new project folder inside F:\\Yum\\Project (e.g. 'Shoe Website') "
                "or F:\\Yum\\Youtube (when subfolder='youtube'). Optionally write starter files right away."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project_name": {"type": "string", "description": "Clear, human-readable project folder name (e.g. 'Shoe Website')."},
                    "project_type": {"type": "string", "description": "Type such as 'website', 'python', 'node', 'unreal', 'youtube', or 'general'."},
                    "description": {"type": "string", "description": "Short summary of what the project is for."},
                    "subfolder": {"type": "string", "enum": ["project", "youtube"], "description": "Target subfolder under F:\\Yum (default 'project')."},
                    "initial_files": {"type": "object", "description": "Optional mapping of relative file path to file content (e.g. {'index.html': '...'})."},
                },
                "required": ["project_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_projects",
            "description": "List all projects inside F:\\Yum\\Project, F:\\Yum\\Youtube, and Yum's repo, with their detected type and run command.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_project",
            "description": "Automatically detect how to run a project (website in browser, Node dev/start, Python entry script, or Unreal .uproject) and launch it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Project name or substring (e.g. 'Shoe Website')."},
                },
                "required": ["project"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_windows",
            "description": "List open visible Windows applications and window titles.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_window",
            "description": "Bring an open Windows app/window to the foreground.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_or_title": {"type": "string", "description": "Application name or window title substring to focus."},
                },
                "required": ["app_or_title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_in_app",
            "description": "Focus (or open) an app like Notepad, Word, Brave, or VS Code and type/paste text directly into it (use this whenever the user asks to write/type inside Notepad or another app instead of saving a file in the project folder!).",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_or_title": {"type": "string", "description": "Application name or window title substring (e.g. 'Notepad', 'Word', 'Brave', 'VS Code')."},
                    "text": {"type": "string", "description": "Text content to type or paste into the app."},
                    "press_enter": {"type": "boolean", "description": "Whether to press Enter after typing/pasting (default false)."},
                },
                "required": ["app_or_title", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "research_in_browser",
            "description": "Search a topic, open the top result visibly in the user's browser so they can see it, and return a concise summary. After calling, ask if they just want to learn about it or turn it into a YouTube video / script.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Topic or question to research visibly in the browser."},
                    "open_top_result": {"type": "boolean", "description": "Open the top search result in the browser (default true)."},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_in_app",
            "description": "Open or focus an app (defaults to Notepad), open a fresh new note/tab (Ctrl+N) when the editor is already open so previous notes stay separate, and visibly stream/type text live in front of the user (press Esc to stop).",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text content to write live into the app."},
                    "app": {"type": "string", "description": "Target app name or window title (default 'notepad')."},
                    "live_typing": {"type": "boolean", "description": "Stream text visibly chunk-by-chunk (default true)."},
                    "press_enter": {"type": "boolean", "description": "Press Enter after finishing (default false)."},
                    "new_note": {"type": "boolean", "description": "Open a new blank tab/document (Ctrl+N) in an already-open editor before writing (default true). Set false only if the user explicitly asks to continue in the same note."},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_idea",
            "description": "Quickly capture an idea or note into Yum's unified idea inbox (e.g. when the user says 'I got an idea about...') and flash a brief confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "idea": {"type": "string", "description": "The idea or note to save."},
                    "topic": {"type": "string", "description": "Optional topic or project tag (e.g. 'Quiet Morning', 'YouTube')."},
                },
                "required": ["idea"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_ideas",
            "description": "List saved ideas from Yum's unified idea inbox, optionally filtered by topic.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Optional topic/keyword filter."},
                    "limit": {"type": "integer", "description": "Maximum ideas to return (default 15)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_idea",
            "description": "Delete a saved idea by numeric ID, or 'all' to clear the idea inbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "idea_id": {"type": "string", "description": "Numeric idea ID or 'all'."},
                },
                "required": ["idea_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_create_note",
            "description": (
                "Create a brand-new Markdown note or script inside the user's Obsidian Vault "
                "(defaults to '00 Inbox', never overwrites existing notes) and open it directly in Obsidian."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Note title / filename (e.g. 'Video Script', 'Project Idea')."},
                    "content": {"type": "string", "description": "Full Markdown content of the note or script."},
                    "folder": {"type": "string", "description": "Vault folder (default '00 Inbox'; e.g. '02 Projects', '04 Resources', '05 Knowledge')."},
                    "tags": {"type": "string", "description": "Optional comma-separated Obsidian tags (e.g. 'youtube, script')."},
                    "open_in_obsidian": {"type": "boolean", "description": "Open the created note in Obsidian immediately (default true)."},
                },
                "required": ["title", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_append_daily",
            "description": "Append a timestamped note, thought, or log entry to today's Obsidian daily note (01 Daily/YYYY-MM-DD.md).",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "The entry text to append to today's daily note."},
                    "heading": {"type": "string", "description": "Optional subheading (e.g. 'Ideas', 'Tasks', 'Journal')."},
                    "open_in_obsidian": {"type": "boolean", "description": "Open today's daily note in Obsidian after appending (default false)."},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_search_notes",
            "description": "Search the user's Obsidian Vault for notes matching a keyword or phrase in titles or content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keyword or phrase."},
                    "folder": {"type": "string", "description": "Optional vault subfolder to restrict the search."},
                    "limit": {"type": "integer", "description": "Maximum matching notes to return (default 10)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_read_note",
            "description": "Read the full Markdown contents of a note in the user's Obsidian Vault by title or relative path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_name": {"type": "string", "description": "Note title or relative path (e.g. 'Project Hub' or 'Home')."},
                },
                "required": ["note_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obsidian_open_note",
            "description": "Open an existing note directly inside the Obsidian app.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_name": {"type": "string", "description": "Note title or relative path in the Obsidian Vault."},
                },
                "required": ["note_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "allow_distraction",
            "description": "Temporarily allow a site/app keyword during an active lock-in focus session (e.g. 'allow youtube for 10 minutes for research').",
            "parameters": {
                "type": "object",
                "properties": {
                    "site": {"type": "string", "description": "Site or app keyword to allow (e.g. 'youtube', 'reddit')."},
                    "minutes": {"type": "integer", "description": "Minutes to allow (1..120, default 10)."},
                },
                "required": ["site"],
            },
        },
    },
]


# ============================================================
# TOOL HANDLERS
# ============================================================

RAW_TOOL_HANDLERS = {
    "web_search": web_search,
    "open_search_result": open_search_result,
    "research_in_browser": research_in_browser,
    "get_crypto_price": get_crypto_price,
    "open_application": open_application,
    "open_project": open_project,
    "close_project": close_project,
    "get_system_info": get_system_info,
    "get_active_window": get_active_window,
    "open_website": open_website,
    "read_page": read_page,
    "find_on_page": find_on_page,
    "click": click,
    "type_text": type_text,
    "press_key": press_key,
    "scroll": scroll,
    "wait": wait,
    "youtube_search": youtube_search,
    "browser_screenshot": browser_screenshot,
    "list_tabs": list_tabs,
    "switch_tab": switch_tab,
    "close_tab": close_tab,
    "new_tab": new_tab,
    "dismiss_overlays": dismiss_overlays,
    "wait_for_download": wait_for_download,
    "analyze_screen": analyze_screen,
    "analyze_active_window": analyze_active_window,
    "read_screen_text": read_screen_text,
    "set_volume": set_volume,
    "get_volume": get_volume,
    "close_application": request_close_application,
    "list_project_files": list_project_files,
    "read_project_file": read_project_file,
    "create_project_file": create_project_file,
    "write_project_file": write_project_file,
    "create_project_folder": create_project_folder,
    "append_project_note": append_project_note,
    "set_timer": set_timer,
    "set_reminder": set_reminder,
    "list_active_timers_and_reminders": list_active_timers_and_reminders,
    "cancel_timer": cancel_timer,
    "add_todo": add_todo,
    "list_todos": list_todos,
    "complete_todo": complete_todo,
    "delete_todo": delete_todo,
    "clear_completed_todos": clear_completed_todos,
    "media_play_pause": media_play_pause,
    "media_next_track": media_next_track,
    "media_previous_track": media_previous_track,
    "media_stop": media_stop,
    "lock_pc": lock_pc,
    "sleep_pc": sleep_pc,
    "set_brightness": set_brightness,
    "get_brightness": get_brightness,
    "empty_recycle_bin": empty_recycle_bin,
    "clean_temp_files": clean_temp_files,
    "kill_frozen_processes": kill_frozen_processes,
    "get_disk_space": get_disk_space,
    "search_software": search_software,
    "install_software": install_software,
    "update_all_software": update_all_software,
    "organize_folder": organize_folder,
    "search_pc_files": search_pc_files,
    "add_journal_entry": add_journal_entry,
    "read_recent_journal": read_recent_journal,
    "gui_click": gui_click,
    "gui_type": gui_type,
    "gui_hotkey": gui_hotkey,
    "set_workspace_mode": set_workspace_mode,
    "run_terminal_command": run_terminal_command,
    "git_status": git_status,
    "git_diff": git_diff,
    "git_log": git_log,
    "git_commit": git_commit,
    "git_branch": git_branch,
    "get_daily_briefing": get_daily_briefing,
    "get_daily_standup_recap": get_daily_standup_recap,
    "get_routine": get_routine,
    "save_routine": save_routine,
    "start_focus": start_focus,
    "stop_focus": stop_focus,
    "get_focus_status": get_focus_status,
    "allow_distraction": allow_distraction,
    "save_idea": save_idea,
    "list_ideas": list_ideas,
    "delete_idea": delete_idea,
    "remember_commitment": remember_commitment,
    "list_commitments": list_commitments,
    "update_commitment": update_commitment,
    "snooze_reminder": snooze_reminder,
    "save_skill": save_skill,
    "list_skills": list_skills,
    "forget_skill": forget_skill,
    "start_background_research_to_script": start_background_research_to_script,
    "start_background_project": start_background_project,
    "list_background_jobs": list_background_jobs,
    "analyze_active_workflow": analyze_active_workflow,
    "get_screen_work_context": get_screen_work_context,
    "overlay_draw_box": overlay_draw_box,
    "overlay_draw_arrow": overlay_draw_arrow,
    "overlay_draw_text": overlay_draw_text,
    "overlay_point_at": overlay_point_at,
    "overlay_explain": overlay_explain,
    "overlay_clear": overlay_clear,
    "set_goal_plan": set_goal_plan,
    "update_plan_progress": update_plan_progress,
    "review_my_progress": review_my_progress,
    "set_mood": set_mood,
    "get_now_playing": get_now_playing,
    "create_new_project": create_new_project,
    "list_projects": list_projects,
    "run_project": run_project,
    "list_windows": list_windows,
    "focus_window": focus_window,
    "type_in_app": type_in_app,
    "write_in_app": write_in_app,
    "obsidian_create_note": obsidian_create_note,
    "obsidian_append_daily": obsidian_append_daily,
    "obsidian_search_notes": obsidian_search_notes,
    "obsidian_read_note": obsidian_read_note,
    "obsidian_open_note": obsidian_open_note,
}

# Every tool invocation through TOOL_HANDLERS passes through tools.dispatcher safety & UI confirmation
TOOL_HANDLERS = {
    name: make_guarded_handler(name, handler)
    for name, handler in RAW_TOOL_HANDLERS.items()
}


import json as _json
import re as _re
from pathlib import Path as _Path
from config import PROJECT_ROOT as _PROJECT_ROOT

_TOOLS_BY_NAME = {t["function"]["name"]: t for t in TOOLS}
TOOL_SETTINGS_PATH = _PROJECT_ROOT / "data" / "tool_settings.json"

# Toggleable tool groups (ready for UI Settings on/off switches; nothing deleted)
TOOL_GROUPS = {
    "research_browser": {
        "label": "Research & Browser",
        "default_enabled": True,
        "tools": [
            "web_search", "open_search_result", "research_in_browser", "open_website", "read_page",
            "youtube_search", "list_tabs", "switch_tab", "close_tab", "new_tab",
        ],
    },
    "apps_windows": {
        "label": "Apps & Windows",
        "default_enabled": True,
        "tools": [
            "open_application", "close_application", "get_active_window",
            "list_windows", "focus_window", "type_in_app", "write_in_app",
        ],
    },
    "vision_overlays": {
        "label": "Screen Vision & Overlays",
        "default_enabled": True,
        "tools": [
            "analyze_screen", "analyze_active_window", "overlay_point_at",
            "overlay_draw_box", "overlay_draw_arrow", "overlay_draw_text",
            "overlay_explain", "overlay_clear",
        ],
    },
    "focus_tasks": {
        "label": "Focus, Timers & Tasks",
        "default_enabled": True,
        "tools": [
            "start_focus", "stop_focus", "get_focus_status", "allow_distraction",
            "set_timer", "set_reminder", "cancel_timer", "list_active_timers_and_reminders",
            "add_todo", "list_todos", "complete_todo", "delete_todo",
        ],
    },
    "notes_projects": {
        "label": "Notes & Projects",
        "default_enabled": True,
        "tools": [
            "save_idea", "list_ideas", "delete_idea",
            "list_projects", "open_project", "close_project", "list_project_files",
            "read_project_file", "create_project_file", "write_project_file",
            "append_project_note",
            "obsidian_create_note", "obsidian_append_daily",
            "obsidian_search_notes", "obsidian_read_note", "obsidian_open_note",
        ],
    },
    "system_basics": {
        "label": "System Basics",
        "default_enabled": True,
        "tools": ["set_volume", "set_brightness", "get_system_info"],
    },
    "media": {
        "label": "Media & Music Controls",
        "default_enabled": True,
        "tools": [
            "media_play_pause", "media_next_track", "media_previous_track",
            "media_stop", "get_now_playing",
        ],
    },
    "dev_admin": {
        "label": "Developer, Git & PC Admin",
        "default_enabled": False,
        "tools": [
            "run_terminal_command", "git_status", "git_diff", "git_log",
            "git_commit", "git_branch", "run_project", "create_new_project",
            "create_project_folder", "search_software", "install_software",
            "update_all_software", "clean_temp_files", "empty_recycle_bin",
            "kill_frozen_processes", "organize_folder", "get_disk_space",
            "lock_pc", "sleep_pc",
        ],
    },
    "low_level_automation": {
        "label": "Low-Level Browser & GUI Clicks",
        "default_enabled": False,
        "tools": [
            "click", "type_text", "press_key", "scroll", "wait",
            "dismiss_overlays", "wait_for_download", "browser_screenshot",
            "find_on_page", "gui_click", "gui_type", "gui_hotkey",
            "set_workspace_mode",
        ],
    },
    "extra_productivity": {
        "label": "Journal, Coaching & Routines",
        "default_enabled": False,
        "tools": [
            "add_journal_entry", "read_recent_journal", "get_daily_briefing",
            "get_daily_standup_recap", "get_routine", "save_routine",
            "save_skill", "list_skills", "forget_skill", "remember_commitment",
            "list_commitments", "update_commitment", "set_goal_plan",
            "update_plan_progress", "review_my_progress", "set_mood",
            "snooze_reminder", "clear_completed_todos",
        ],
    },
    "background_and_extra": {
        "label": "Background Jobs & Extras",
        "default_enabled": False,
        "tools": [
            "start_background_research_to_script", "start_background_project",
            "list_background_jobs", "get_crypto_price", "read_screen_text",
            "get_screen_work_context", "analyze_active_workflow",
            "get_volume", "get_brightness", "search_pc_files",
        ],
    },
}

_TOOL_TO_GROUP = {
    tool_name: group_id
    for group_id, meta in TOOL_GROUPS.items()
    for tool_name in meta["tools"]
}


def get_tool_settings() -> dict:
    """Return effective group and per-tool enabled flags merged with data/tool_settings.json."""
    groups = {gid: meta["default_enabled"] for gid, meta in TOOL_GROUPS.items()}
    tool_overrides: dict[str, bool] = {}
    if TOOL_SETTINGS_PATH.exists():
        try:
            saved = _json.loads(TOOL_SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for gid, val in (saved.get("groups") or {}).items():
                    if gid in groups and isinstance(val, bool):
                        groups[gid] = val
                for tname, val in (saved.get("tools") or {}).items():
                    if tname in _TOOLS_BY_NAME and isinstance(val, bool):
                        tool_overrides[tname] = val
        except Exception:
            pass
    return {"groups": groups, "tools": tool_overrides}


def save_tool_settings(groups: dict | None = None, tools: dict | None = None) -> dict:
    """Persist group/tool toggle overrides to data/tool_settings.json for UI Settings."""
    current = get_tool_settings()
    if isinstance(groups, dict):
        for gid, val in groups.items():
            if gid in current["groups"] and isinstance(val, bool):
                current["groups"][gid] = val
    if isinstance(tools, dict):
        for tname, val in tools.items():
            if tname in _TOOLS_BY_NAME and isinstance(val, bool):
                current["tools"][tname] = val
    TOOL_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOOL_SETTINGS_PATH.write_text(_json.dumps(current, indent=2), encoding="utf-8")
    return current


def is_tool_enabled(tool_name: str, settings: dict | None = None) -> bool:
    """Check whether a tool is currently enabled (per-tool override > group toggle > default)."""
    if tool_name not in _TOOLS_BY_NAME:
        return False
    cfg = settings if settings is not None else get_tool_settings()
    if tool_name in cfg["tools"]:
        return cfg["tools"][tool_name]
    gid = _TOOL_TO_GROUP.get(tool_name)
    if gid is not None:
        return cfg["groups"].get(gid, True)
    return True


def get_tool_catalog() -> list[dict]:
    """Return grouped tool metadata and live enabled states for the Settings UI."""
    cfg = get_tool_settings()
    catalog = []
    for gid, meta in TOOL_GROUPS.items():
        catalog.append({
            "id": gid,
            "label": meta["label"],
            "enabled": cfg["groups"][gid],
            "default_enabled": meta["default_enabled"],
            "tools": [
                {"name": t, "enabled": is_tool_enabled(t, cfg)}
                for t in meta["tools"]
                if t in _TOOLS_BY_NAME
            ],
        })
    return catalog

_FAST_MAX_TOOLS = 8
_BRAIN_MAX_TOOLS = 12

# Narrow everyday voice intent buckets for fast mode (9B-friendly, max 8 tools)
_FAST_TOOL_GROUPS = [
    # web_browser (split narrowly so YouTube requests don't pull unrelated search tools)
    (
        ("youtube", "yt", "video", "watch", "trailer"),
        ["open_website", "youtube_search"],
    ),
    (
        ("crypto", "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "dogecoin", "doge", "coin price"),
        ["get_crypto_price", "web_search"],
    ),
    (
        (
            "search", "research", "investigate", "google", "news", "weather", "price",
            "who is", "what is the latest", "latest", "recent", "current", "trending",
            "look up", "find out", "find online", "learn about", "tell me about",
            "explain", "overview", "update", "info", "information", "article", "topic",
            "summary", "summarize", "study", "compare", "fact", "what happened",
            "open result", "first result", "second result",
        ),
        ["research_in_browser", "web_search", "open_search_result", "open_website"],
    ),
    (
        ("website", "url", "browse", "browser", "webpage", "link", "site"),
        ["open_website", "open_search_result", "web_search"],
    ),
    # apps
    (
        ("open", "launch", "start", "chrome", "brave", "notepad", "calculator", "vscode", "vs code", "explorer", "telegram", "app", "program"),
        ["open_application", "open_website"],
    ),
    (
        ("close", "quit", "exit"),
        ["close_application", "close_tab", "close_project"],
    ),
    (
        ("tab", "tabs", "close tab", "new tab", "switch tab"),
        ["close_tab", "list_tabs", "switch_tab", "new_tab"],
    ),
    # media_audio
    (
        ("play", "pause", "resume", "next", "skip", "previous", "prev", "stop music", "song", "music", "track", "spotify", "vlc", "media", "now playing", "what's playing"),
        ["media_play_pause", "media_next_track", "media_previous_track", "media_stop", "get_now_playing"],
    ),
    (
        ("volume", "mute", "unmute", "louder", "quieter", "turn up", "turn down", "speaker", "audio", "sound"),
        ["set_volume", "get_volume"],
    ),
    # system_power
    (
        ("brightness", "brighter", "dim", "dimmer", "backlight"),
        ["set_brightness", "get_brightness"],
    ),
    (
        ("lock", "sleep", "suspend", "hibernate"),
        ["lock_pc", "sleep_pc"],
    ),
    (
        ("time", "date", "battery", "memory", "ram", "cpu", "computer", "system info"),
        ["get_system_info"],
    ),
    # screen_vision
    (
        ("screen", "window", "ocr", "looking at", "monitor", "on my monitor", "what is this", "what's this", "whats this", "screenshot", "capture", "visible"),
        ["analyze_active_window", "analyze_screen", "read_screen_text", "get_active_window"],
    ),
    # timers_todos
    (
        ("timer", "timers", "remind", "reminder", "reminders", "snooze", "alarm", "countdown", "minutes", "hours", "seconds"),
        ["set_timer", "set_reminder", "snooze_reminder", "list_active_timers_and_reminders", "cancel_timer"],
    ),
    (
        ("todo", "todos", "to-do", "task", "tasks", "remember to", "need to", "have to", "clear completed", "clear done"),
        ["add_todo", "list_todos", "complete_todo", "delete_todo", "clear_completed_todos"],
    ),
    # focus_goals_mood
    (
        ("focus session", "pomodoro", "deep work", "stop focus", "focus status", "start focus", "lock in", "allow youtube", "distraction"),
        ["start_focus", "stop_focus", "get_focus_status", "allow_distraction"],
    ),
    (
        ("idea", "ideas", "got an idea", "save idea", "my ideas", "delete idea"),
        ["save_idea", "list_ideas", "delete_idea"],
    ),
    (
        ("goal", "goals", "plan", "progress", "mood", "feeling"),
        ["set_goal_plan", "update_plan_progress", "review_my_progress", "set_mood"],
    ),
    # files_notes
    (
        ("obsidian", "vault", "daily note", "inbox", "script", "note", "notes", "write down", "jot down"),
        ["obsidian_create_note", "obsidian_append_daily", "obsidian_search_notes", "obsidian_read_note", "obsidian_open_note", "append_project_note"],
    ),
    (
        ("file", "files", "folder", "document", "organize", "downloads", "desktop", "directory"),
        ["create_project_file", "append_project_note", "read_project_file", "list_project_files", "search_pc_files", "organize_folder"],
    ),
    # briefing_journal
    (
        ("journal", "diary", "reflect", "reflection"),
        ["add_journal_entry", "read_recent_journal"],
    ),
    (
        ("briefing", "standup", "recap", "morning"),
        ["get_daily_briefing", "get_daily_standup_recap"],
    ),
]

# Advanced Deep/Agent intent buckets allowed only in brain mode
_BRAIN_TOOL_GROUPS = [
    (
        ("read page", "webpage", "on the page", "find on page", "summarize page", "article", "browser screenshot"),
        ["open_website", "read_page", "find_on_page", "browser_screenshot"],
    ),
    (
        ("click", "type", "enter text", "fill", "press key", "scroll", "wait", "dismiss", "overlay", "download"),
        ["click", "type_text", "press_key", "scroll", "wait", "read_page", "dismiss_overlays", "wait_for_download"],
    ),
    (
        ("tab", "tabs", "switch tab", "close tab", "new tab"),
        ["list_tabs", "switch_tab", "close_tab", "new_tab"],
    ),
    (
        ("gui", "mouse", "coordinate", "hotkey", "shortcut", "type into", "type in", "press enter", "alt tab", "list windows", "focus window", "switch window"),
        ["gui_click", "gui_type", "gui_hotkey", "list_windows", "focus_window", "type_in_app", "get_active_window"],
    ),
    (
        ("workspace", "coding mode", "focus mode", "gaming mode", "workflow"),
        ["set_workspace_mode", "analyze_active_workflow", "get_screen_work_context"],
    ),
    (
        ("git", "commit", "branch", "diff", "repo", "repository"),
        ["git_status", "git_diff", "git_log", "git_commit", "git_branch"],
    ),
    (
        ("terminal", "command", "shell", "powershell", "cmd", "pytest", "python", "npm", "pip", "test", "tests", "script"),
        ["run_terminal_command", "list_project_files", "read_project_file"],
    ),
    (
        ("project", "projects", "new project", "run project", "write file", "edit file", "overwrite", "create folder", "mkdir", "open project", "close project"),
        ["list_projects", "create_new_project", "open_project", "close_project", "run_project", "list_project_files", "read_project_file", "create_project_file", "write_project_file", "create_project_folder", "append_project_note"],
    ),
    (
        ("routine", "routines", "skill", "skills", "save skill", "forget skill"),
        ["get_routine", "save_routine", "save_skill", "list_skills", "forget_skill"],
    ),
    (
        ("commitment", "commitments", "promise", "promised", "follow up", "follow-up"),
        ["remember_commitment", "list_commitments", "update_commitment"],
    ),
    (
        ("background", "job", "jobs", "youtube script", "research script", "scaffold"),
        ["start_background_research_to_script", "start_background_project", "list_background_jobs"],
    ),
    (
        ("overlay", "highlight", "point at", "draw box", "draw arrow", "draw text", "diagram", "visual", "clear overlay"),
        ["overlay_explain", "overlay_point_at", "overlay_draw_box", "overlay_draw_arrow", "overlay_draw_text", "overlay_clear"],
    ),
    (
        ("install", "winget", "software", "package", "update all", "upgrade"),
        ["search_software", "install_software", "update_all_software"],
    ),
    (
        ("temp", "junk", "recycle bin", "trash", "clean", "cleanup", "frozen", "not responding", "hung", "disk space", "storage"),
        ["clean_temp_files", "empty_recycle_bin", "kill_frozen_processes", "get_disk_space"],
    ),
]


def _matches_keywords(lower_text: str, keywords: tuple) -> bool:
    for kw in keywords:
        if _re.search(r"\b" + _re.escape(kw) + r"\b", lower_text):
            return True
    return False


_SMALLTALK_RE = _re.compile(
    r"^(?:(?:hey|hi|hello|yo|sup|good morning|good evening)\b.*|"
    r"(?:how are you|what are you doing|who are you|what can you do|nice to meet you|thanks|thank you)\b.*)$"
)
_IMPERATIVE_FALLBACK_RE = _re.compile(
    r"\b(?:can you|could you|would you|please|i want you to|i need you to|help me|go ahead|check|find|search|research|open|look|create|make|write|set|turn|show me|tell me)\b"
)
_CORE_FALLBACK_TOOLS = [
    "web_search",
    "open_search_result",
    "get_crypto_price",
    "open_website",
    "youtube_search",
    "open_application",
    "analyze_active_window",
    "set_timer",
]

# Lean Gemini Live voice toolset (enabled core tools; optional groups toggleable via tool_settings.json)
_LIVE_CORE_TOOLS = [
    "research_in_browser",
    "web_search",
    "open_search_result",
    "open_website",
    "read_page",
    "youtube_search",
    "list_tabs",
    "switch_tab",
    "close_tab",
    "new_tab",
    "open_application",
    "close_application",
    "get_active_window",
    "list_windows",
    "focus_window",
    "write_in_app",
    "set_volume",
    "set_brightness",
    "get_system_info",
    "media_play_pause",
    "media_next_track",
    "media_previous_track",
    "analyze_active_window",
    "analyze_screen",
    "overlay_point_at",
    "overlay_draw_box",
    "overlay_draw_arrow",
    "overlay_draw_text",
    "overlay_explain",
    "overlay_clear",
    "set_timer",
    "set_reminder",
    "list_active_timers_and_reminders",
    "cancel_timer",
    "add_todo",
    "list_todos",
    "complete_todo",
    "delete_todo",
    "start_focus",
    "stop_focus",
    "get_focus_status",
    "allow_distraction",
    "save_idea",
    "list_ideas",
    "delete_idea",
    "open_project",
    "close_project",
    "append_project_note",
    "obsidian_create_note",
    "obsidian_append_daily",
    "obsidian_search_notes",
    "obsidian_read_note",
    "obsidian_open_note",
]


def select_tools_for_query(user_text: str, mode: str = "fast") -> list:
    """Return narrow, mode-appropriate, enabled tool schemas for the user's message."""
    cfg = get_tool_settings()
    if mode == "live":
        names = [n for n in _LIVE_CORE_TOOLS if is_tool_enabled(n, cfg)]
        # Also expose tools from any optional (default-disabled) group or tool explicitly turned ON
        for gid, meta in TOOL_GROUPS.items():
            if not meta["default_enabled"] and cfg["groups"].get(gid):
                for n in meta["tools"]:
                    if is_tool_enabled(n, cfg) and n not in names:
                        names.append(n)
        for n, enabled in cfg["tools"].items():
            if enabled and n not in names and n in _TOOLS_BY_NAME:
                names.append(n)
        return [_TOOLS_BY_NAME[n] for n in names if n in _TOOLS_BY_NAME]
    if not user_text:
        return []
    lower = _re.sub(r"\b(?:uh+|um+|er+|ah+)\b", " ", user_text.lower())
    lower = " ".join(lower.split())
    is_brain = (mode == "brain")
    groups = (_BRAIN_TOOL_GROUPS + _FAST_TOOL_GROUPS) if is_brain else _FAST_TOOL_GROUPS
    cap = _BRAIN_MAX_TOOLS if is_brain else _FAST_MAX_TOOLS

    selected_names = []
    for keywords, names in groups:
        if _matches_keywords(lower, keywords):
            for name in names:
                if is_tool_enabled(name, cfg) and name not in selected_names:
                    selected_names.append(name)
                    if len(selected_names) >= cap:
                        return [_TOOLS_BY_NAME[n] for n in selected_names]

    if not selected_names and not _SMALLTALK_RE.match(lower) and _IMPERATIVE_FALLBACK_RE.search(lower):
        selected_names = [n for n in _CORE_FALLBACK_TOOLS if is_tool_enabled(n, cfg)][:cap]

    return [_TOOLS_BY_NAME[n] for n in selected_names]
