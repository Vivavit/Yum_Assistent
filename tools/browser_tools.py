"""
Browser tools for Yum (V4) bridging to BrowserManager (Playwright/CDP).
"""

import re
import time
from typing import Optional
from urllib.parse import urlparse

from browser_manager import (
    get_browser_manager,
    initialize_browser,
)
from config import (
    BROWSER_CONFIRMATION_TIMEOUT_SECONDS,
    BROWSER_CONSEQUENTIAL_CLICK_PATTERNS,
    BROWSER_SENSITIVE_FIELD_PATTERNS,
)
from tools.audit import audit_tool_event

PENDING_BROWSER_ACTION = None


def ensure_browser() -> str:
    """Ensure browser is initialized."""
    try:
        return initialize_browser()
    except Exception as error:
        return f"Failed to initialize browser: {error}"


def request_browser_action(
    action: str,
    target: str,
    details: str = "",
    text: Optional[str] = None,
) -> str:
    """Ask for confirmation before a consequential browser action (keeping sensitive text redacted)."""
    global PENDING_BROWSER_ACTION
    if not isinstance(action, str) or action not in ("click", "type_text"):
        return "Invalid action for confirmation."
    if not isinstance(target, str) or not target.strip():
        return "Target cannot be empty."

    clean_target = target.strip()
    clean_details = details.strip() if isinstance(details, str) else ""
    PENDING_BROWSER_ACTION = {
        "action": action,
        "target": clean_target,
        "details": clean_details,
        "text": text,
        "expires_at": time.monotonic() + BROWSER_CONFIRMATION_TIMEOUT_SECONDS,
    }
    base = f"About to {action} '{clean_target}'."
    if clean_details:
        base += f" {clean_details}"
    result = f"{base} Confirm? (yes/no)"
    audit_tool_event(f"confirm_browser_{action}", {"target": clean_target, "details": clean_details}, result)
    return result


def confirm_browser_action(response: str) -> Optional[str]:
    """Resolve a pending browser action confirmation from yes/no response."""
    global PENDING_BROWSER_ACTION
    if PENDING_BROWSER_ACTION is None:
        return None

    if time.monotonic() >= PENDING_BROWSER_ACTION["expires_at"]:
        action = PENDING_BROWSER_ACTION["action"]
        target = PENDING_BROWSER_ACTION["target"]
        PENDING_BROWSER_ACTION = None
        result = f"The {action} confirmation expired, so I left it alone."
        audit_tool_event(f"confirm_browser_{action}", {"target": target, "confirmed": False, "expired": True}, result)
        return result

    normalized_text = " ".join(response.lower().split()) if isinstance(response, str) else ""
    affirmative = re.match(
        r"^(?:yes|yeah|yep|sure|okay|ok|do it|go ahead)(?:\b|,|\.)",
        normalized_text,
    )
    if affirmative:
        pending = PENDING_BROWSER_ACTION
        PENDING_BROWSER_ACTION = None
        action = pending["action"]
        target = pending["target"]
        details = pending.get("details", "")
        pending_text = pending.get("text")

        # Execute confirmed action directly via browser manager
        init_result = ensure_browser()
        if "Failed" in init_result:
            result = init_result
        else:
            bm = get_browser_manager()
            if action == "click":
                result = bm.click(target)
            elif action == "type_text":
                if pending_text is not None:
                    result = bm.type_text(target, pending_text)
                else:
                    text_match = re.search(r"Type\s+'([^']+)'", details)
                    if text_match:
                        result = bm.type_text(target, text_match.group(1))
                    else:
                        result = f"Confirmed {action} on '{target}', but need the text to type. Please repeat the command."
            else:
                result = f"Unknown action: {action}"

        audit_tool_event(f"confirm_browser_{action}", {"target": target, "confirmed": True}, result)
        return result

    negative = re.match(
        r"^(?:no|no thanks|cancel|stop|don't)(?:\b|,|\.)",
        normalized_text,
    )
    if negative:
        action = PENDING_BROWSER_ACTION["action"]
        target = PENDING_BROWSER_ACTION["target"]
        PENDING_BROWSER_ACTION = None
        result = f"Okay, I didn't {action} '{target}'."
        audit_tool_event(f"confirm_browser_{action}", {"target": target, "confirmed": False}, result)
        return result

    return "I still need a clear yes or no before proceeding."


def open_website(url: str, browser: str = "brave") -> str:
    """Open a validated HTTP(S) URL in Yum's persistent browser session."""
    if not isinstance(url, str) or not url.strip():
        return "I need a website address to open."

    cleaned_url = url.strip().strip("<>\"'").rstrip(".,!?;:)")
    md_match = re.match(r"^\[[^\]]*\]\((https?://[^)\s]+)\)$", cleaned_url, re.IGNORECASE)
    if md_match:
        cleaned_url = md_match.group(1)
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", cleaned_url) and not re.match(
        r"^https?://", cleaned_url, re.IGNORECASE
    ):
        return "I can only open normal HTTP or HTTPS website addresses."
    if "://" not in cleaned_url:
        cleaned_url = f"https://{cleaned_url}"

    parsed_url = urlparse(cleaned_url)
    if (
        parsed_url.scheme not in {"http", "https"}
        or not parsed_url.netloc
        or parsed_url.username
        or parsed_url.password
    ):
        return "I can only open normal HTTP or HTTPS website addresses."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.navigate(cleaned_url, browser=browser)


def read_page() -> str:
    """Read the currently opened webpage and return structured content."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    page_data = bm.read_page()

    lines = [
        f"Title: {page_data.get('title', 'Unknown')}",
        f"URL: {page_data.get('url', 'Unknown')}",
        "",
        "Headings:",
    ]
    for h in page_data.get("headings", []):
        lines.append(f"  - {h}")

    lines.append("")
    lines.append("Links:")
    for link in page_data.get("links", []):
        lines.append(f"  - {link}")

    lines.append("")
    lines.append("Buttons:")
    for btn in page_data.get("buttons", []):
        lines.append(f"  - {btn}")

    lines.append("")
    lines.append("Forms:")
    for form in page_data.get("forms", []):
        lines.append(f"  - {form}")

    lines.append("")
    lines.append("Content:")
    lines.append(page_data.get("content", "No content extracted."))

    return "\n".join(lines)


def find_on_page(query: str) -> str:
    """Find relevant content on the current webpage."""
    if not isinstance(query, str) or not query.strip():
        return "I need a search query."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.find_on_page(query.strip())


def click(target: str) -> str:
    """Click an element by visible text, link text, or accessible name."""
    if not isinstance(target, str) or not target.strip():
        return "I need a target to click."

    target = target.strip()

    # Check for consequential actions that require confirmation
    for pattern in BROWSER_CONSEQUENTIAL_CLICK_PATTERNS:
        if re.search(pattern, target, re.IGNORECASE):
            return request_browser_action(
                "click",
                target,
                "This may submit a form, make a purchase, or perform an irreversible action.",
            )

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.click(target)


def type_text(target: str, text: str) -> str:
    """Enter text into an input field on the current page."""
    if not isinstance(target, str) or not target.strip():
        return "I need a target field."
    if not isinstance(text, str):
        return "I need text to type."

    target = target.strip()

    # Check for sensitive fields that require confirmation
    for pattern in BROWSER_SENSITIVE_FIELD_PATTERNS:
        if re.search(pattern, target, re.IGNORECASE):
            return request_browser_action(
                "type_text",
                target,
                f"About to type into a sensitive field. Text length: {len(text)} characters.",
                text=text,
            )

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.type_text(target, text)


def press_key(key: str) -> str:
    """Press a keyboard key on the current page."""
    if not isinstance(key, str) or not key.strip():
        return "I need a key to press."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.press_key(key.strip())


def scroll(direction: str, amount: int = 500) -> str:
    """Scroll the current page up or down."""
    if not isinstance(direction, str) or direction.lower() not in ("up", "down"):
        return "Direction must be 'up' or 'down'."
    if not isinstance(amount, int):
        return "Amount must be an integer."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.scroll(direction.lower(), amount)


def wait(seconds: float) -> str:
    """Wait for dynamic content to load on the current page."""
    if not isinstance(seconds, (int, float)):
        return "Seconds must be a number."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.wait(float(seconds))


def youtube_search(query: str, play_first: bool = True, index: int = 1) -> str:
    """Search YouTube and optionally play a result."""
    if not isinstance(query, str) or not query.strip():
        return "I need a search query for YouTube."
    if not isinstance(play_first, bool):
        return "play_first must be true or false."
    if not isinstance(index, int):
        return "Index must be an integer."

    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.youtube_search(query.strip(), play_first, index)


def browser_screenshot() -> str:
    """Capture a screenshot of the current browser page."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    try:
        screenshot_path = bm.screenshot()
        return f"Browser screenshot saved to {screenshot_path}"
    except Exception as error:
        return f"Browser screenshot failed: {error}"


def list_tabs() -> str:
    """List all open browser tabs."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    pages = bm.get_pages()
    if not pages:
        return "No tabs open."

    lines = ["Open tabs:"]
    for p in pages:
        current_marker = " <- current" if p.get("is_current") else ""
        lines.append(f"  {p['index']}. {p['title']} ({p['url']}){current_marker}")
    return "\n".join(lines)


def switch_tab(index: int) -> str:
    """Switch to a different browser tab by index."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result
    if not isinstance(index, int):
        return "Index must be an integer."

    bm = get_browser_manager()
    return bm.switch_page(index)


_BROWSER_PROCESS_STEMS = (
    "brave",
    "chrome",
    "chromium",
    "msedge",
    "edge",
    "firefox",
    "opera",
    "vivaldi",
    "arc",
)


def _close_active_browser_tab_hotkey() -> str:
    """Focus the active or front-most browser window and send Ctrl+W to close its current tab."""
    import ctypes
    import shutil
    import subprocess
    import sys
    from tools.win32_utils import enumerate_visible_windows, get_foreground_window_info
    from tools.windows_hands import _focus_hwnd

    target_win = None
    fg = get_foreground_window_info()
    if fg:
        fg_proc = (fg.get("process") or "").lower()
        if any(stem in fg_proc for stem in _BROWSER_PROCESS_STEMS):
            target_win = fg

    if target_win is None:
        for win in enumerate_visible_windows(skip_titles={"Program Manager", "Screen Overlay"}, include_process=True):
            proc = (win.get("process") or "").lower()
            if any(stem in proc for stem in _BROWSER_PROCESS_STEMS):
                target_win = win
                break

    if target_win is None:
        return "I couldn't find an open browser window to close a tab in."

    _focus_hwnd(target_win["hwnd"])
    time.sleep(0.15)

    if sys.platform == "win32":
        user32 = ctypes.windll.user32
        VK_CONTROL = 0x11
        VK_W = 0x57
        KEYEVENTF_KEYUP = 0x0002
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_W, 0, 0, 0)
        user32.keybd_event(VK_W, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
    else:
        xdotool = shutil.which("xdotool")
        if not xdotool:
            return "Closing browser tabs on Linux without remote debugging requires 'xdotool'."
        subprocess.run([xdotool, "key", "--clearmodifiers", "ctrl+w"], timeout=3, shell=False, check=False)

    browser_label = (target_win.get("process") or "browser").removesuffix(".exe")
    return f"Closed the current tab in {browser_label}."


def close_tab(index: Optional[int] = None) -> str:
    """Close a browser tab by index, or close the current active browser tab if no index is given."""
    if index is not None and (not isinstance(index, int) or isinstance(index, bool)):
        return "Index must be an integer."

    bm = get_browser_manager()
    if bm.is_initialized() and not bm._is_direct_browser and bm._context:
        pages = bm._context.pages
        if pages:
            if index is None:
                try:
                    target_idx = pages.index(bm.current_page)
                except ValueError:
                    target_idx = len(pages) - 1
            else:
                target_idx = index
            if 0 <= target_idx < len(pages):
                if len(pages) == 1:
                    return _close_active_browser_tab_hotkey()
                return bm.close_page(target_idx)
            return f"Invalid tab index {target_idx}. Valid range: 0-{len(pages) - 1}."

    return _close_active_browser_tab_hotkey()


def new_tab() -> str:
    """Open a new blank browser tab."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.new_page()


def dismiss_overlays() -> str:
    """Dismiss cookie/consent overlays on the current page."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result

    bm = get_browser_manager()
    return bm.dismiss_overlays()


def wait_for_download(timeout: int = 60000) -> str:
    """Wait for a download to complete and return the file path."""
    init_result = ensure_browser()
    if "Failed" in init_result:
        return init_result
    if not isinstance(timeout, int):
        return "Timeout must be an integer (milliseconds)."

    bm = get_browser_manager()
    return bm.wait_for_download(timeout)
