"""
Direct regex intent matchers for fast command routing.
"""

import re
from typing import Optional, Tuple


def _clean_spoken_fillers(text: str) -> str:
    """Normalize speech hesitation fillers ('uh', 'um', 'er', 'ah') without altering query words."""
    if not isinstance(text, str):
        return ""
    cleaned = re.sub(r"\b(?:uh+|um+|er+|ah+)\b[, ]*", " ", text, flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def find_direct_close_request(text: str) -> Optional[str]:
    """Extract a direct request to close an approved user application."""
    if not isinstance(text, str):
        return None
    names = {
        "google chrome": "chrome",
        "chrome": "chrome",
        "brave browser": "brave",
        "brave": "brave",
        "visual studio code": "vs code",
        "vs code": "vs code",
        "notepad": "notepad",
        "calculator": "calculator",
        "telegram": "telegram",
    }
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    match = re.search(
        rf"\b(?:close|quit|exit)\s+(?:the\s+)?({alternatives})\b",
        text.lower(),
    )
    return names[match.group(1)] if match else None


def find_direct_application_request(text: str) -> Optional[str]:
    """Extract an explicit open/launch request for an approved application."""
    if not isinstance(text, str):
        return None

    application_names = {
        "google chrome": "chrome",
        "chrome": "chrome",
        "brave browser": "brave",
        "brave": "brave",
        "web browser": "brave",
        "browser": "brave",
        "visual studio code": "vs code",
        "vs code": "vs code",
        "file explorer": "file explorer",
        "notepad": "notepad",
        "calculator": "calculator",
        "telegram": "telegram",
    }
    # If this is a compound command (e.g. "open notepad and write hello"), let LLM handle the workflow
    if re.search(r"\b(?:and\s+(?:write|type|note|create|make))\b", text.lower()):
        return None

    names = "|".join(
        re.escape(name)
        for name in sorted(application_names, key=len, reverse=True)
    )
    match = re.search(
        rf"\b(?:open|launch|start)\s+(?:the\s+)?({names})\b",
        text.lower(),
    )
    if not match:
        generic_match = re.match(
            r"^(?:hey\s+yum,?\s*|yum,?\s*)?(?:can you\s+|could you\s+|please\s+)?(?:open|launch|start)\s+(?:the\s+)?([a-z][a-z0-9._-]{1,20}(?:\s+[a-z][a-z0-9._-]{1,15})?)(?:\s+app)?[.!?]?$",
            text.strip().lower(),
        )
        if not generic_match:
            return None
        candidate = generic_match.group(1).strip(" ._-")
        non_apps = {
            "my project", "the project", "website", "the website", "http", "https", "www",
            "it", "this", "that", "up", "tab", "new tab", "window", "link", "page",
            "your eyes", "mind", "door", "conversation", "chat", "discussion",
        }
        if (
            candidate in non_apps
            or candidate.startswith(("http", "www."))
            or "project" in candidate
            or "vs code" in candidate
            or "vscode" in candidate
            or "file" in candidate
            or "youtube" in candidate
        ):
            return None
        return candidate
    return application_names[match.group(1)]


def find_direct_project_request(text: str) -> Optional[str]:
    """Extract a direct request to open the approved Yum project or VS Code project."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    if re.search(
        r"\b(?:open|launch|start)\s+(?:(?:a|the|my)\s+)?(?:blank\s+|new\s+)?(?:yum\s+)?project(?:\s+in\s+vs\s*code)?\b",
        lowered,
    ) or re.search(r"\b(?:open|launch)\s+(?:vs\s*code|visual studio code)\s+with\s+(?:a\s+)?(?:blank\s+|new\s+)?project\b", lowered):
        return "yum project"
    if re.search(
        r"\b(?:open|launch|start)\s+(?:(?:my|the)\s+)?(?:yum\s+)?project\b",
        lowered,
    ):
        return "yum project"
    return None


def find_direct_create_file_request(text: str) -> Optional[Tuple[str, str]]:
    """
    Extract direct file creation requests like:
    - 'create a file called hello.txt and write world'
    - 'create file test.py with content print(1)'
    - 'make a file notes.txt'
    Returns (filename, content).
    """
    if not isinstance(text, str):
        return None
    match = re.search(
        r"\b(?:create|make)\s+(?:a\s+)?file\s+(?:called\s+|named\s+)?([a-zA-Z0-9_.-]+)"
        r"(?:\s+(?:and\s+write|with\s+content|with\s+text|and\s+put)\s+(.+))?",
        text,
        re.IGNORECASE,
    )
    if match:
        filename = match.group(1).strip()
        content = match.group(2).strip() if match.group(2) else ""
        return filename, content
    return None


def find_direct_note_request(text: str) -> Optional[Tuple[str, str]]:
    """
    Extract direct note-taking requests like:
    - 'create a note called ideas and write mobile app'
    - 'write a note about our discussion'
    - 'take a note: need to update docs'
    Returns (note_name, note_content).
    """
    if not isinstance(text, str):
        return None
    # 'create a note called <name> and write <content>'
    match = re.search(
        r"\b(?:create|take|write|save)\s+(?:a\s+)?note\s+(?:called\s+|named\s+)?([a-zA-Z0-9_-]+)\s+"
        r"(?:and\s+write|with\s+content|about|that)\s+(.+)",
        text,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip(), match.group(2).strip()

    # 'take a note: <content>' or 'write a note that <content>'
    match2 = re.search(
        r"\b(?:take|write|save)\s+(?:a\s+)?note(?:\s*[:\-]\s*|\s+(?:that|about)\s+)(.+)",
        text,
        re.IGNORECASE,
    )
    if match2:
        return "general_notes", match2.group(1).strip()
    return None



def find_direct_website_request(text: str) -> Optional[Tuple[str, str]]:
    """Extract a direct website request and optional browser choice."""
    if not isinstance(text, str):
        return None

    cleaned_text = _clean_spoken_fillers(text)
    lowered = cleaned_text.lower()
    # Let YouTube search/play handler own compound "open youtube and search/play ..." requests
    if re.search(r"\b(?:youtube|yt)\s+and\s+(?:search|find|look\s+up|play|watch|listen)\b", lowered):
        return None

    browser = "chrome" if re.search(r"\b(?:in|using|with)\s+(?:google\s+)?chrome\b", lowered) else "brave"
    verb_prefix = r"\b(?:open(?:\s+up)?|pull\s+up|bring\s+up|go\s+to|visit|load)\s+(?:the\s+)?(?:website\s+)?"
    aliases = {
        "youtube": "https://www.youtube.com",
        "github": "https://github.com",
        "google": "https://www.google.com",
        "reddit": "https://www.reddit.com",
        "gmail": "https://mail.google.com",
        "chatgpt": "https://chatgpt.com",
        "claude": "https://claude.ai",
        "wikipedia": "https://www.wikipedia.org",
        "netflix": "https://www.netflix.com",
        "twitch": "https://www.twitch.tv",
    }
    for name, url in aliases.items():
        if re.search(rf"{verb_prefix}{name}\b(?!\.[a-z])", lowered):
            return url, browser

    if not re.search(r"\b(?:open(?:\s+up)?|pull\s+up|bring\s+up|go\s+to|visit|load)\b", lowered):
        return None
    match = re.search(
        r"(?:(?:https?://)|(?:www\.))[^\s]+|"
        r"\b[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*"
        r"\.(?:com|org|net|dev|io|ai|co|edu|gov|tv|me|app|gg|info|biz|xyz|tech|site|online|uk|de|jp|fr|ca|au|in|vn)"
        r"(?:/[^\s]*)?",
        cleaned_text,
        re.IGNORECASE,
    )
    if not match:
        return None
    return match.group(0).rstrip(".,!?;:)"), browser


def find_direct_youtube_request(text: str) -> Optional[str]:
    """Extract a direct YouTube search or play request."""
    if not isinstance(text, str):
        return None
    lowered = _clean_spoken_fillers(text).lower().strip().rstrip("?.!,; ")

    has_yt = bool(re.search(r"\b(?:youtube|yt)\b", lowered))

    def _normalize_vague_music(q: str) -> str:
        if q in {"a song", "some music", "some songs", "music", "the music", "the song", "songs", "some tunes", "tunes"}:
            return "music"
        return q

    open_yt_match = re.search(
        r"\b(?:open(?:\s+up)?|pull\s+up|bring\s+up|go\s+to|visit|load)\s+(?:the\s+)?(?:youtube|yt)\s+and\s+"
        r"(?:search(?:\s+for)?|find|look\s+up|play|watch|listen\s+to)\s+(.+)$",
        lowered,
    )
    if open_yt_match:
        query = open_yt_match.group(1).strip()
        query = re.sub(r"^(?:like,?\s*|uh,?\s*|um,?\s*)+", "", query).strip(" ,.!?")
        query = _normalize_vague_music(re.sub(r"^the\s+(music|song)$", r"\1", query))
        if query:
            return query

    yt_play_match = re.search(
        r"\b(?:play|listen to|watch|put on)\s+(.+?)\s+(?:on|in)\s+(?:youtube|yt)$",
        lowered,
    )
    if yt_play_match:
        query = yt_play_match.group(1).strip()
        query = re.sub(r"^(?:like,?\s*|uh,?\s*|um,?\s*)+", "", query).strip(" ,.!?")
        query = _normalize_vague_music(re.sub(r"^the\s+(music|song)$", r"\1", query))
        if query:
            return query

    play_match = re.match(
        r"^(?:(?:hey\s+yum|yum|okay|ok|alright|well|you\s+know)[, ]+)*"
        r"(?:(?:please|can\s+you|could\s+you|would\s+you|let\s+me|i\s+want\s+to)\s+)*"
        r"(?:play|listen\s+to|watch|put\s+on)\s+(.+)$",
        lowered,
    )
    if play_match:
        query = re.sub(r"\s+(?:on|in)\s+(?:youtube|yt)$", "", play_match.group(1)).strip()
        query = re.sub(r"^(?:like,?\s*|uh,?\s*|um,?\s*)+", "", query).strip(" ,.!?")
        query = re.sub(r"^the\s+(music|song)$", r"\1", query)
        # If user explicitly said YouTube (with an actual query), or asked to play a specific named song/artist
        if query in ("youtube", "yt"):
            return None
        if has_yt and query:
            return _normalize_vague_music(query)
        non_media = {
            "music", "the music", "a song", "some music", "some", "something",
            "a song for me", "some for me", "some music for me", "video", "the video", "it",
            "me", "us", "out", "games", "a game", "video games", "chess", "with me",
            "tv", "television",
        }
        if (
            query
            and query not in non_media
            and not query.startswith(("with ", "out ", "how ", "what ", "why ", "if "))
            and not re.search(r"\b(?:can i|ask you|question)\b", query)
        ):
            return query

    search_match = re.search(
        r"\b(?:search|find|look up)\s+(?:youtube|yt)\s+(?:for\s+)?(.+)$",
        lowered,
    )
    if search_match:
        return search_match.group(1).strip()

    search_match_rev = re.search(
        r"\b(?:search|find|look up)\s+(.+?)\s+(?:on|in)\s+(?:youtube|yt)$",
        lowered,
    )
    if search_match_rev:
        return search_match_rev.group(1).strip()

    return None


def find_direct_web_search_request(text: str) -> Optional[str]:
    """Extract a direct web search or research query (e.g., 'search the web for X', 'research on AI')."""
    if not isinstance(text, str):
        return None
    lowered = _clean_spoken_fillers(text).lower().strip().rstrip("?.!,; ")

    # Avoid stealing YouTube or local project/git/file/todo commands
    if re.search(r"\b(?:youtube|yt|git|to-?do|todos?|tasks?|files?|folders?|project)\b", lowered):
        return None

    patterns = [
        r"^(?:please\s+|can you\s+|could you\s+)?(?:search|look up|find)\s+(?:the\s+web|the\s+internet|online|google)\s+(?:for\s+|about\s+|on\s+)?(.+)$",
        r"^(?:please\s+|can you\s+|could you\s+)?(?:search|look up|find)\s+(.+?)\s+(?:on\s+the\s+web|on\s+google|online)$",
        r"^(?:(?:hey\s+yum|yum|okay|ok|alright|so)[, ]+)*(?:(?:please|can\s+you|could\s+you|would\s+you|i\s+want\s+you\s+to|help\s+me)\s+)*(?:google|search\s+up|look\s+up|search\s+for|search\s+about|research\s+(?:on|about)|research|find\s+out\s+about)\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            query = re.sub(r"\s+(?:for\s+me|online|on\s+the\s+web)$", "", match.group(1)).strip(" ,.!?")
            if query and not re.match(
                r"^(?:my\s+pc|the\s+pc|chrome|brave|notepad|calculator|vs\s*code|file\s+explorer)$",
                query,
            ):
                return query

    return None


def find_direct_screen_request(text: str) -> Optional[str]:
    """Extract a direct read-only request to inspect the screen."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    if re.search(
        r"\b(?:what am i looking at|describe (?:my|the)?\s*screen|check (?:my|the)?\s*screen|"
        r"look at (?:my|the)?\s*screen|inspect (?:my|the)?\s*screen|"
        r"what(?:'s| is) on (?:my|the)?\s*screen|what(?:'s| is) wrong with (?:this|the) window)\b",
        lowered,
    ):
        return text
    return None


def find_direct_ocr_request(text: str) -> bool:
    """Detect a direct request to read text from the screen."""
    if not isinstance(text, str):
        return False
    return bool(re.search(
        r"\b(?:read|extract)\s+(?:the\s+)?(?:text|words)\s+"
        r"(?:on|from)\s+(?:the\s+)?screen\b|"
        r"\bwhat does (?:the\s+)?screen say\b|"
        r"\bread my screen\b",
        text.lower(),
    ))


def find_direct_volume_request(text: str) -> Optional[Tuple[str, Optional[int]]]:
    """Extract direct volume read or set requests."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    if re.search(r"\b(?:what(?:'s| is)\s+(?:the\s+)?volume|volume level)\b", lowered):
        return "get", None
    match = re.search(
        r"\b(?:set|change|turn)\s+(?:the\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*(?:percent|%)?\b",
        lowered,
    )
    if match:
        return "set", int(match.group(1))
    return None


def find_direct_project_file_request(text: str) -> Optional[Tuple[str, Optional[str]]]:
    """Extract simple direct requests to inspect the approved project."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    if re.search(r"\b(?:list|show)\s+(?:the\s+)?(?:project\s+)?files\b", lowered):
        return "list", None
    match = re.search(
        r"\b(?:read|show me)\s+(?:the\s+)?file\s+([\w./\\-]+)\b",
        text,
        re.IGNORECASE,
    )
    if match:
        return "read", match.group(1)
    return None


def find_direct_active_window_request(text: str) -> bool:
    """Detect direct questions about the currently focused window."""
    if not isinstance(text, str):
        return False
    return bool(re.search(
        r"\b(?:what(?:'s| is)\s+(?:the\s+)?(?:active|current|focused)\s+"
        r"(?:window|app|application)|which\s+(?:window|app|application)\s+is\s+(?:open|active|focused))\b",
        text.lower(),
    ))


def find_direct_system_info_request(text: str) -> Optional[str]:
    """Map simple read-only questions to approved system info types."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    patterns = {
        "time": r"\bwhat(?:'s| is)?\s+(?:the\s+)?time\b|\bcurrent time\b",
        "date": r"\bwhat(?:'s| is) the date\b|\btoday(?:'s| is the) date\b",
        "battery": r"(?:check|what(?:'s| is)|how much|show)\s+(?:my\s+|the\s+)?battery\b|\bbattery\s+(?:level|status|percentage|percent|life|left)\b",
        "memory": r"(?:check|what(?:'s| is)|how much|show)\s+(?:my\s+|the\s+)?(?:memory|ram)\b|\b(?:memory|ram)\s+(?:usage|status|used|free|left)\b",
        "computer": r"\bcomputer name\b|\bhostname\b",
    }
    for info_type, pattern in patterns.items():
        if re.search(pattern, lowered):
            return info_type
    return None


_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45, "sixty": 60,
}

def find_direct_timer_request(text: str) -> Optional[Tuple[int, str]]:
    """Extract direct timer or duration-alarm requests: duration in seconds and optional label."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip().rstrip("?.!, ")
    for word, digit in _WORD_NUMBERS.items():
        lowered = re.sub(rf"\b{word}\b", str(digit), lowered)

    match = re.search(
        r"\b(?:(?:set|start|check|make|put)\s+(?:a\s+|an\s+)?)?(?:timer|alarm)\s+(?:for\s+)?(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)(?:\s+(?:for|called|to)\s+(.+))?",
        lowered,
    )
    if match:
        val = int(match.group(1))
        unit = match.group(2)
        label = match.group(3).strip() if match.group(3) else "Timer"
        if unit.startswith("s"):
            seconds = val
        elif unit.startswith("m"):
            seconds = val * 60
        elif unit.startswith("h"):
            seconds = val * 3600
        else:
            seconds = val * 60
        return seconds, label
    return None


def find_direct_reminder_request(text: str) -> Optional[Tuple[str, str]]:
    """Extract direct reminder requests: target time string and reminder message."""
    if not isinstance(text, str):
        return None

    # Pattern: remind me in 20 minutes to <message> OR remind me at 4:30 pm to <message>
    match = re.search(
        r"\bremind\s+me\s+(in\s+\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)|at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s+(?:to\s+|that\s+)?(.+)",
        text,
        re.IGNORECASE,
    )
    if match:
        target_str = match.group(1).strip()
        message = match.group(2).strip()
        return target_str, message
    return None


def find_direct_list_timers_request(text: str) -> bool:
    """Detect requests to list active timers or reminders."""
    if not isinstance(text, str):
        return False
    return bool(re.search(
        r"\b(?:what\s+timers|list\s+timers|show\s+timers|check\s+timers|any\s+(?:active\s+)?(?:timers|reminders))\b",
        text.lower(),
    ))


def find_direct_cancel_timer_request(text: str) -> Optional[str]:
    """Detect requests to cancel timers or reminders."""
    if not isinstance(text, str):
        return None
    match = re.search(
        r"\b(?:cancel|stop|delete)\s+(?:the\s+)?(?:timer|reminder)s?(?:\s+(?:for|called)\s+(.+))?",
        text.lower(),
    )
    if match:
        target = match.group(1).strip() if match.group(1) else "all"
        return target
    return None


def find_direct_active_window_vision_request(text: str) -> Optional[str]:
    """Detect requests to inspect, explain, or troubleshoot the currently active window."""
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    vision_patterns = [
        r"\b(?:what(?:'s| is) wrong with (?:this|my|the) code)\b",
        r"\b(?:explain (?:this|my|the) (?:code|error|window|page))\b",
        r"\b(?:what does this (?:error|exception|window) (?:mean|say))\b",
        r"\b(?:how (?:do i|to) fix this error)\b",
        r"\b(?:summarize this (?:window|page|screen|article))\b",
        r"\b(?:look at this (?:code|error|window|page))\b",
        r"\b(?:help me with this (?:code|error|window))\b",
    ]
    for pat in vision_patterns:
        if re.search(pat, lowered):
            return text
    return None


def find_direct_add_todo_request(text: str) -> Optional[Tuple[str, str]]:
    """Detect requests to add a task to the to-do list."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()

    raw_task = None

    # Check for: add/put/remember/remind ... to [my] to-do list [,] <task>
    # e.g. "add to my to-do list, finish with O, record with O tomorrow"
    # or "can you add Yum? I have to my to-do list, finish learning AI model tomorrow"
    if not re.search(r"^(?:what|show|list|check|is|are)\b", lowered):
        post_match = re.search(r"\b(?:add|put|save)\b.*?\bto[-\s]?do(?:\s*list)?\b[:,\s]+(.+)", lowered)
        if post_match:
            raw_task = post_match.group(1).strip()

    # Pattern A: add/put <task> to/on my to-do list
    if not raw_task:
        pA = re.search(r"\b(?:add|put)\s+(.+?)\s+(?:to|on)\s+(?:my\s+)?to[-\s]?do(?:\s*list)?\b", lowered)
        if pA:
            candidate = pA.group(1).strip()
            if len(candidate) > 2 and candidate not in ("it", "this", "that"):
                raw_task = candidate

    # Pattern B: add to [my] to-do list <task> or remember to <task>
    if not raw_task:
        pB = re.search(
            r"\b(?:add\s+(?:.*?\s+)?to\s+(?:my\s+)?to[-\s]?do(?:\s*list)?|remember\s+to(?!\s+do\b)|remind\s+me\s+to)\b[:\s,]+(.+)",
            lowered,
        )
        if pB:
            raw_task = pB.group(1).strip()

    if not raw_task:
        return None

    # Clean leading prefixes
    raw_task = re.sub(r"^(?:that\s+)?(?:i\s+(?:have|need)\s+to\s+|to\s+)", "", raw_task).strip()
    raw_task = raw_task.strip(":,.- ")

    # Check for due date at the end, e.g. "tomorrow", "today", "tonight"
    due_date = "today"
    raw_clean = raw_task.rstrip(".,;!? ")
    due_match = re.search(r"\b(?:due\s+)?(tomorrow|tmr|today|tonight)\b$", raw_clean)
    if due_match:
        due_date = due_match.group(1)
        raw_task = raw_clean[:due_match.start()].strip()
    else:
        raw_task = raw_clean

    raw_task = raw_task.strip(":,.- ")
    if raw_task and len(raw_task) > 1:
        return raw_task, due_date
    return None


def find_direct_list_todos_request(text: str) -> Optional[str]:
    """Detect requests to view or read out the to-do list."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    if re.search(
        r"\b(?:what(?:'s|\s+is)\s+(?:on\s+)?my\s+(?:to[-\s]?do|task)\s*list|show\s+(?:my\s+)?(?:to[-\s]?do|task)\s*list|list\s+(?:my\s+)?(?:to[-\s]?do|task)s?|check\s+(?:my\s+)?(?:to[-\s]?do|task)s?|what\s+do\s+i\s+need\s+to\s+do\s*(?:today|tomorrow)?)\b",
        lowered,
    ):
        if "tomorrow" in lowered:
            return "tomorrow"
        if "today" in lowered:
            return "today"
        if "completed" in lowered or "done" in lowered:
            return "completed"
        return "pending"
    return None


def find_direct_delete_todo_request(text: str) -> Optional[str]:
    """Detect requests to delete or remove tasks from the to-do list."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    # e.g. "remove 2 and 3", "delete 2 and 3", "remove task 2", "delete tasks 1, 2"
    m_num = re.search(
        r"\b(?:remove|delete|clear)\s+(?:the\s+)?(?:(?:tasks?|to[-\s]?dos?|items?|numbers?)\s+)?(#?\s*\d+(?:\s*(?:and|,|&)\s*#?\s*\d+)*)\b",
        lowered,
    )
    if m_num:
        return m_num.group(1).strip()

    m_named = re.search(
        r"\b(?:remove|delete|clear)\s+(?:the\s+)?(?:tasks?|to[-\s]?dos?|items?)\s+(['\"]?.+?['\"]?)(?:\s+from\s+(?:my\s+)?(?:to[-\s]?do\s*list|tasks?))?$",
        lowered,
    )
    if m_named:
        val = m_named.group(1).strip(" '\"\t.!?")
        if val and not any(w in val for w in ("file", "folder", "directory", "cache", "history", "downloads", "desktop")):
            return val

    m_list = re.search(
        r"\b(?:remove|delete)\s+(.+?)\s+from\s+(?:my\s+)?(?:to[-\s]?do\s*list|tasks?)\b",
        lowered,
    )
    if m_list:
        val = m_list.group(1).strip(" '\"\t.!?")
        if val and not any(w in val for w in ("file", "folder", "directory", "cache", "history", "downloads", "desktop")):
            return val

    if re.search(r"\b(?:clear|delete|empty)\s+(?:my\s+)?(?:to[-\s]?do\s*list|completed tasks?)\b", lowered):
        return "all"
    return None


def find_direct_complete_todo_request(text: str) -> Optional[str]:
    """Detect requests to mark a task as finished/completed."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    # If text is an ADD command, do not match complete!
    if "add" in lowered and ("to-do" in lowered or "todo" in lowered or "task" in lowered):
        return None
    if any(w in lowered for w in ("remove", "delete", "clear")):
        return None
    if ("to-do list" in lowered or "todo list" in lowered) and not re.search(r"\b(?:mark|check\s*off)\b", lowered):
        return None

    # 1. Patterns like "mark task 1 as done" or "mark gym as finished"
    m1 = re.search(
        r"\b(?:mark|check\s*off|set)\s+(?:task|to[-\s]?do|item)?\s*(?:#?\s*([0-9]+)|(.+?))\s+(?:as\s+)?(?:done|completed?|finished)\b",
        lowered,
    )
    if m1:
        val = m1.group(1) or m1.group(2)
        return val.strip().strip("\"'") if val else None

    # 2. Patterns like "complete task 1", "finish task 2"
    m2 = re.search(
        r"\b(?:complete|finish|check\s*off)\s+(?:task|to[-\s]?do|item)\s*(?:#?\s*([0-9]+)|['\"]?([^'\"]+)['\"]?)\b",
        lowered,
    )
    if m2:
        val = m2.group(1) or m2.group(2)
        return val.strip().strip("\"'") if val else None

    # 3. Direct "complete 1", "finish 2"
    m3 = re.search(r"\b(?:complete|finish|check\s*off)\s+#?([0-9]+)\b", lowered)
    if m3:
        return m3.group(1)

    return None


def find_direct_media_request(text: str) -> Optional[str]:
    """Detect requests to control media playback."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    # Let YouTube search/playback handle explicit "play ... on/in youtube/yt" requests
    if re.search(r"\b(?:play|listen\s+to|watch|put\s+on)\b.*\b(?:on|in)\s+(?:youtube|yt)\b", lowered):
        return None
    # Match pause, resume, plus music (whisper mistranscription of pause music), play music, youtube pause/play
    if re.search(r"\b(?:pause(?:\s+(?:the\s+)?(?:music|song|video|youtube|playback|it))?|resume(?:\s+(?:the\s+)?(?:music|song|video|youtube|playback|it))?|unpause|plus\s+music|toggle\s+(?:music|playback|youtube)|play\s+(?:music|the\s+music|youtube|the\s+song)|music\s+pause|video\s+pause)\b", lowered):
        return "play_pause"
    if lowered in ("pause", "resume", "unpause", "pause music", "resume music", "play music", "plus music", "pause video", "toggle music", "toggle playback", "pause youtube", "play youtube"):
        return "play_pause"

    if re.search(r"\b(?:next\s+(?:song|track)|skip\s+(?:this\s+)?(?:song|track))\b", lowered):
        return "next"
    if re.search(r"\b(?:previous\s+(?:song|track)|last\s+(?:song|track)|replay\s+(?:song|track))\b", lowered):
        return "previous"
    if re.search(r"\b(?:stop\s+(?:music|playback|the\s+song))\b", lowered):
        return "stop"
    return None


def find_direct_lock_pc_request(text: str) -> bool:
    """Detect requests to lock the workstation."""
    if not isinstance(text, str):
        return False
    lowered = text.lower().strip()
    return bool(re.search(r"\b(?:lock(?:\s+(?:my|the))?\s+(?:pc|computer|screen|workstation))\b", lowered))


def find_direct_maintenance_request(text: str) -> Optional[str]:
    """Detect requests for PC cleanup and maintenance."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    # Recycle bin / Recycler bin / trash / recycle thing
    if re.search(r"\b(?:empty|clear|clean(?:\s+out)?)\s+(?:the\s+)?(?:recycle[rs]?\s*bin|recycle[rs]?|trash(?:\s*bin)?|bin)\b", lowered) or \
       re.search(r"\b(?:recycle[rs]?\s*bin|recycle\s+thing)\b", lowered):
        return "recycle_bin"
    if re.search(r"\b(?:clean(?:\s+up)?\s+(?:my\s+)?(?:pc|junk|temp(?:\s+files)?)|clear\s+temp(?:\s+files)?)\b", lowered):
        return "clean_temp"
    if re.search(r"\b(?:kill|close|terminate)\s+(?:frozen|unresponsive|not\s+responding)\s+(?:apps?|programs?|processes?)\b", lowered):
        return "kill_frozen"
    if re.search(r"\b(?:check\s+(?:disk|storage)\s*space|(?:how\s+much\s+)?free\s+space|disk\s*space)\b", lowered):
        return "disk_space"
    return None


def find_direct_workspace_mode_request(text: str) -> Optional[str]:
    """Detect requests to switch workspace presets."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    match = re.search(r"\b(?:activate|switch\s+to|enable|set)?\s*(coding|focus|gaming)\s+mode\b", lowered)
    if match:
        return match.group(1)
    return None


def find_direct_organize_request(text: str) -> Optional[str]:
    """Detect requests to organize folder contents."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    match = re.search(r"\b(?:organize|clean\s+up|sort)\s+(?:my\s+)?(downloads?|desktop|pictures?|photos?|features?|documents?|docs?|videos?)\s*(?:folder)?\b", lowered)
    if match:
        target = match.group(1)
        if "download" in target:
            return "downloads"
        elif "desk" in target:
            return "desktop"
        elif "picture" in target or "photo" in target or "feature" in target:
            return "pictures"
        elif "doc" in target:
            return "documents"
        elif "video" in target:
            return "videos"
    # Support "clean up the file inside with <name>" or "clean up <name> folder"
    m_custom = re.search(r"\b(?:clean\s+up|organize)\s+(?:the\s+(?:file|folder)s?\s+(?:inside|in)\s+with\s+|the\s+folder\s+)(.+)", lowered)
    if m_custom:
        return m_custom.group(1).strip(" ._-\"'")
    return None


def find_direct_git_request(text: str) -> Optional[tuple]:
    """Detect direct Git requests (status, diff, log, branches)."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    if re.search(r"\b(?:check\s+)?git\s+status\b", lowered):
        return "git_status", {}
    if re.search(r"\b(?:check\s+)?git\s+diff\b", lowered):
        staged = "staged" in lowered
        return "git_diff", {"staged": staged}
    if re.search(r"\b(?:check\s+)?(?:git\s+log|recent\s+commits?)\b", lowered):
        return "git_log", {"max_commits": 5}
    if re.search(r"\b(?:check\s+)?(?:git\s+branch|list\s+branches)\b", lowered):
        return "git_branch", {}
    return None


def find_direct_agent_goal_request(text: str) -> Optional[str]:
    """Detect requests for Yum V5 autonomous agent execution."""
    if not isinstance(text, str):
        return None
    from llm.agent import is_agent_goal
    if is_agent_goal(text):
        return text.strip()
    return None


def find_direct_routine_request(text: str) -> Optional[str]:
    """Detect requests for daily briefings or standup recaps."""
    if not isinstance(text, str):
        return None
    lowered = text.lower().strip()
    if re.search(r"\b(?:give\s+me\s+my\s+)?(?:morning\s+briefing|daily\s+briefing|morning\s+update)\b", lowered):
        return "briefing"
    if re.search(r"\b(?:give\s+me\s+my\s+)?(?:daily\s+standup|standup\s+recap|what\s+did\s+i\s+do\s+today|daily\s+recap)\b", lowered):
        return "standup"
    return None


def find_direct_workflow_request(text: str) -> bool:
    """Detect requests to analyze current on-screen workflow context."""
    if not isinstance(text, str):
        return False
    lowered = text.lower().strip()
    return bool(re.search(r"\b(?:what\s+am\s+i\s+working\s+on|check\s+my\s+workflow|analyze\s+my\s+workflow|what('?s|\s+is)\s+my\s+context)\b", lowered))


def find_direct_sleep_pc_request(text: str) -> bool:
    """Detect requests to put the PC into sleep/standby mode (including common Whisper slips 'slip'/'flip')."""
    if not isinstance(text, str):
        return False
    lowered = text.lower().strip().rstrip("?.!, ")
    return bool(re.search(
        r"\b(?:put\s+(?:my|the)\s+(?:pc|computer|system|laptop)\s+(?:into\s+|to\s+)?(?:a\s+)?(?:sleep|slip|flip)|"
        r"sleep\s+(?:my|the)\s+(?:pc|computer|system|laptop)|"
        r"go\s+to\s+sleep\s+mode)\b",
        lowered,
    ))


def find_direct_app_and_type_request(text: str) -> Optional[Tuple[str, str]]:
    """Detect compound requests like 'open Notepad and write I love you in it'."""
    if not isinstance(text, str):
        return None
    match = re.search(
        r"\b(?:open|launch|start)\s+(notepad)\s+and\s+(?:write|type|put)\s*[,:]?\s*(.+)$",
        text.strip(),
        re.IGNORECASE,
    )
    if match:
        app_name = match.group(1).lower().strip()
        content = match.group(2).strip().rstrip(".!? ")
        content = re.sub(r"\s+(?:in|into|inside)\s+(?:it|there|notepad)$", "", content, flags=re.IGNORECASE).strip(" ,\"'")
        if content:
            return app_name, content
    return None





