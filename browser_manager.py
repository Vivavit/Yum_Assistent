"""
Browser Manager for Yum V4 — Persistent Playwright browser session and active browser integration.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional, List, Dict, Any
from urllib.parse import quote_plus
import psutil
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page, Playwright


# ============================================================
# CONFIGURATION
# ============================================================

from config import (
    BROWSER_PROFILE_DIR,
    BROWSER_HEADLESS,
    BROWSER_NAVIGATION_TIMEOUT,
    BROWSER_MAX_TEXT,
    BROWSER_MAX_WAIT_SECONDS,
    BROWSER_MAX_TABS,
    BROWSER_DOWNLOAD_DIR,
    BROWSER_DOWNLOAD_TIMEOUT,
    BROWSER_AUTO_DISMISS_OVERLAYS,
    BROWSER_OVERLAY_SELECTORS,
)


def is_cdp_port_open(port: int = 9222) -> bool:
    """Check if the CDP remote debugging port is actively listening."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


def is_browser_process_running(process_name: str = "brave.exe") -> bool:
    """Check if the browser executable is already running."""
    if sys.platform != "win32":
        stem = (process_name or "brave").lower().removesuffix(".exe")
        aliases = {stem}
        if stem == "brave":
            aliases.update({"brave", "brave-browser"})
        elif stem == "chrome":
            aliases.update({"chrome", "google-chrome", "chromium", "chromium-browser"})
        try:
            for proc in psutil.process_iter(["name"]):
                name = (proc.info.get("name") or "").lower()
                if name in aliases or any(name.startswith(a) for a in aliases):
                    return True
        except Exception:
            pass
        return False

    try:
        output = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {process_name}", "/NH"],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return process_name.lower() in output.lower()
    except Exception:
        return False


def search_youtube_fast(query: str) -> List[Dict[str, Any]]:
    """Fetch top YouTube search results directly via HTTP in ~0.5s."""
    try:
        encoded_query = quote_plus(query.strip())
        search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        req = urllib.request.Request(search_url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            html = resp.read().decode("utf-8", errors="ignore")

        raw_ids = re.findall(r"/watch\?v=([a-zA-Z0-9_-]{11})", html)
        seen = set()
        video_ids = []
        for vid in raw_ids:
            if vid not in seen:
                seen.add(vid)
                video_ids.append(vid)

        titles = re.findall(r'"title":\{"runs":\[\{"text":"(.*?)"\}\]', html)
        valid_titles = []
        for t in titles:
            try:
                decoded = t.encode().decode('unicode_escape', errors='ignore')
                if len(decoded) > 2:
                    valid_titles.append(decoded)
            except Exception:
                if len(t) > 2:
                    valid_titles.append(t)

        results = []
        for i, vid in enumerate(video_ids[:5]):
            title = valid_titles[i] if i < len(valid_titles) else f"Video {vid}"
            results.append({
                "index": i + 1,
                "title": title,
                "video_id": vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
            })
        return results
    except Exception as e:
        print(f"Fast YouTube search error: {e}")
        return []


# ============================================================
# BROWSER MANAGER CLASS
# ============================================================

class BrowserManager:
    """Manages a persistent Playwright browser context or connects directly to user's active browser."""

    def __init__(self):
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._current_page: Optional[Page] = None
        self._initialized = False
        self._is_cdp = False
        self._is_direct_browser = False
        self._executable_path: Optional[str] = None
        self._downloads: List[Dict[str, Any]] = []
        self._last_reported_download_idx: int = 0

    def initialize(self) -> str:
        """Initialize browser connection (CDP or Direct mode)."""
        if self._initialized:
            return "Browser already initialized."

        self._executable_path = self._find_brave_executable()

        # 1. Check if CDP remote debugging is already active on port 9222
        if is_cdp_port_open(9222):
            try:
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.connect_over_cdp("http://localhost:9222")
                self._context = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
                self._is_cdp = True
                self._setup_context()
                self._initialized = True
                print("Successfully attached to your running Brave browser via CDP on port 9222.")
                return "Attached to active Brave browser via CDP."
            except Exception as e:
                print(f"CDP port 9222 open but connect failed: {e}")

        # 2. If CDP is not active, check if Brave is currently running
        brave_running = is_browser_process_running("brave.exe")

        # We intentionally do NOT auto-launch Brave with remote debugging here.
        # This allows the browser to open normally (without anti-bot issues) when the user just wants to watch YouTube.
        # If the user explicitly started Brave with the debugging port, Block 1 caught it.

        # 3. If Brave is already running without port 9222:
        # DO NOT open an unwanted blank temporary browser window!
        # Instead, enter Direct Browser mode so all tabs and YouTube play directly in your active browser!
        if brave_running:
            self._is_direct_browser = True
            self._initialized = True
            print("Connected to your active Brave browser. Tabs and YouTube will open directly in your window.")
            return "Connected to active Brave browser."

        # 4. Fallback if Brave wasn't found
        self._is_direct_browser = True
        self._initialized = True
        return "Browser initialized in direct launch mode."

    def _ensure_playwright_context(self) -> bool:
        """Ensure an active Playwright browser context is available for page inspection."""
        if self._context:
            return True
        try:
            if not self._playwright:
                self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=True)
            self._context = self._browser.new_context()
            self._setup_context()
            self._is_direct_browser = False
            return True
        except Exception as e:
            print(f"[BrowserManager] Fallback browser launch error: {e}")
            return False

    def _setup_context(self) -> None:
        """Setup context settings, timeouts, and handlers."""
        if not self._context:
            return
        self._context.set_default_timeout(BROWSER_NAVIGATION_TIMEOUT)
        self._context.set_default_navigation_timeout(BROWSER_NAVIGATION_TIMEOUT)
        self._context.on("download", self._on_download)
        pages = self._context.pages
        if pages:
            self._current_page = pages[0]
            for page in pages[1:]:
                try:
                    if page.url == "about:blank":
                        page.close()
                except Exception:
                    pass
        else:
            self._current_page = self._context.new_page()

    def _find_browser_executable(self, browser: str = "brave") -> Optional[str]:
        """Locate the requested browser executable on Windows or Linux."""
        name = (browser or "brave").strip().lower()

        alias_map = {
            "brave": "brave",
            "brave browser": "brave",
            "chrome": "chrome",
            "google chrome": "chrome",
            "chromium": "chromium",
            "chromium-browser": "chromium",
            "edge": "edge",
            "msedge": "edge",
            "microsoft edge": "edge",
            "firefox": "firefox",
            "mozilla firefox": "firefox",
        }
        canonical = alias_map.get(name)
        if not canonical:
            return None

        if sys.platform != "win32":
            linux_candidates_map = {
                "brave": [
                    shutil.which("brave-browser"),
                    shutil.which("brave"),
                    "/usr/bin/brave-browser",
                    "/usr/bin/brave",
                    "/snap/bin/brave",
                ],
                "chrome": [
                    shutil.which("google-chrome"),
                    shutil.which("google-chrome-stable"),
                    shutil.which("chromium"),
                    shutil.which("chromium-browser"),
                    "/usr/bin/google-chrome",
                    "/usr/bin/google-chrome-stable",
                    "/usr/bin/chromium",
                    "/usr/bin/chromium-browser",
                    "/snap/bin/chromium",
                ],
                "chromium": [
                    shutil.which("chromium"),
                    shutil.which("chromium-browser"),
                    "/usr/bin/chromium",
                    "/usr/bin/chromium-browser",
                    "/snap/bin/chromium",
                ],
                "edge": [
                    shutil.which("microsoft-edge"),
                    shutil.which("microsoft-edge-stable"),
                    "/usr/bin/microsoft-edge",
                    "/usr/bin/microsoft-edge-stable",
                ],
                "firefox": [
                    shutil.which("firefox"),
                    "/usr/bin/firefox",
                    "/snap/bin/firefox",
                ],
            }
            for path in linux_candidates_map[canonical]:
                if path and os.path.isfile(path):
                    return path
            return None

        pf = os.environ.get("PROGRAMFILES", "")
        pf86 = os.environ.get("PROGRAMFILES(X86)", "")
        local = os.environ.get("LOCALAPPDATA", "")

        candidates_map = {
            "brave": [
                os.path.join(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(pf86, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(local, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            ],
            "chrome": [
                os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
            ],
            "chromium": [
                os.path.join(pf, "Chromium", "Application", "chrome.exe"),
                os.path.join(local, "Chromium", "Application", "chrome.exe"),
                os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            ],
            "edge": [
                os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"),
            ],
            "firefox": [
                os.path.join(pf, "Mozilla Firefox", "firefox.exe"),
                os.path.join(pf86, "Mozilla Firefox", "firefox.exe"),
                os.path.join(local, "Mozilla Firefox", "firefox.exe"),
            ],
        }
        for path in candidates_map[canonical]:
            if path and os.path.isfile(path):
                return path
        return None

    def _find_brave_executable(self) -> Optional[str]:
        """Find Brave browser executable if available."""
        return self._find_browser_executable("brave")

    def shutdown(self) -> str:
        """Close the browser context if not connected to user's active browser."""
        try:
            if self._context and not self._is_cdp:
                self._context.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        finally:
            self._context = None
            self._browser = None
            self._playwright = None
            self._current_page = None
            self._initialized = False
            self._is_direct_browser = False

        return "Browser shut down."

    def ensure_initialized(self) -> None:
        """Ensure browser is initialized, raise if not."""
        if not self._initialized:
            raise RuntimeError("Browser not initialized. Call initialize() first.")
        if not self._is_direct_browser and (not self._context or not self._current_page):
            raise RuntimeError("Browser not initialized. Call initialize() first.")

    @property
    def current_page(self) -> Page:
        """Get the current active page."""
        self.ensure_initialized()
        if self._current_page and not self._current_page.is_closed():
            return self._current_page

        pages = self._context.pages
        if pages:
            self._current_page = pages[-1]
            return self._current_page

        self._current_page = self._context.new_page()
        return self._current_page

    def get_pages(self) -> List[Dict[str, Any]]:
        """Get list of all open pages/tabs with index, URL, and title."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return [{"index": 0, "title": "Active Browser Window", "url": "active", "is_current": True}]
        pages = self._context.pages
        result = []
        for i, page in enumerate(pages):
            try:
                title = page.title()
                url = page.url
            except Exception:
                title = "Unknown"
                url = "Unknown"
            result.append({
                "index": i,
                "title": title,
                "url": url,
                "is_current": page == self._current_page,
            })
        return result

    def switch_page(self, index: int) -> str:
        """Switch to a page/tab by index."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Tab switching requires remote debugging. Start Brave with the desktop shortcut."
        pages = self._context.pages
        if not pages:
            return "No pages open."
        if index < 0 or index >= len(pages):
            return f"Invalid tab index {index}. Valid range: 0-{len(pages) - 1}."
        self._current_page = pages[index]
        try:
            self._current_page.bring_to_front()
        except Exception:
            pass
        return f"Switched to tab {index}: {self._current_page.url}"

    def close_page(self, index: int) -> str:
        """Close a page/tab by index."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Closing tabs requires remote debugging. Start Brave with the desktop shortcut."
        pages = self._context.pages
        if not pages:
            return "No pages open."
        if index < 0 or index >= len(pages):
            return f"Invalid tab index {index}. Valid range: 0-{len(pages) - 1}."
        if len(pages) <= 1:
            return "Cannot close the last tab."
        page_to_close = pages[index]
        was_current = page_to_close == self._current_page
        page_to_close.close()
        if was_current:
            # Switch to the last remaining page
            remaining = self._context.pages
            if remaining:
                self._current_page = remaining[-1]
        return f"Closed tab {index}."

    def new_page(self) -> str:
        """Open a new blank tab."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return self.navigate("https://www.google.com")
        pages = self._context.pages
        if len(pages) >= BROWSER_MAX_TABS:
            return f"Maximum tabs ({BROWSER_MAX_TABS}) reached. Close a tab first."
        new_page = self._context.new_page()
        self._current_page = new_page
        return f"Opened new tab (total: {len(self._context.pages)})."

    def navigate(self, url: str, browser: str = "brave") -> str:
        """Navigate to a URL in the requested browser or attached Playwright session."""
        if not url.startswith(("http://", "https://")):
            return "Invalid URL: must start with http:// or https://"

        req_browser = (browser or "brave").strip().lower()
        explicit_external = req_browser not in ("", "brave", "brave browser", "chromium")

        if explicit_external or self._is_direct_browser or not self._context:
            if req_browser == "default":
                try:
                    if webbrowser.open(url):
                        return f"Opened {url} in your default browser."
                    return f"Failed to open {url} in your default browser."
                except Exception as fallback_error:
                    return f"Failed to open {url}: {fallback_error}"

            exe = (
                self._find_browser_executable(req_browser)
                if explicit_external
                else (self._executable_path or self._find_brave_executable())
            )
            if exe:
                try:
                    popen_kwargs = (
                        {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
                        if sys.platform == "win32"
                        else {"start_new_session": True}
                    )
                    subprocess.Popen(
                        [exe, url],
                        shell=False,
                        **popen_kwargs,
                    )
                    label = req_browser.title() if explicit_external else "your active browser"
                    return f"Opened {url} in {label}."
                except (FileNotFoundError, OSError):
                    pass
                except Exception as error:
                    return f"Failed to open {url}: {error}"

            try:
                if webbrowser.open(url):
                    return f"Opened {url} in your default browser."
                return f"Failed to open {url}: browser executable not found and default browser fallback failed."
            except Exception as fallback_error:
                return f"Failed to open {url}: {fallback_error}"

        page = self.current_page
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            if response and response.status >= 400:
                return f"Navigation failed with status {response.status}"

            # Avoid waiting on YouTube watch pages which stream continuously
            if "youtube.com/watch" not in url:
                try:
                    page.wait_for_load_state("load", timeout=10000)
                except Exception:
                    pass

            # Auto-dismiss overlays if enabled
            if BROWSER_AUTO_DISMISS_OVERLAYS:
                self.dismiss_overlays()

            return f"Opened {url}"
        except Exception as error:
            return f"Failed to open {url}: {error}"

    def read_page(self) -> Dict[str, Any]:
        """Extract readable content from the current page."""
        self.ensure_initialized()
        if (self._is_direct_browser or not self._context) and not self._ensure_playwright_context():
            return {
                "title": "Active Browser Tab",
                "url": "active",
                "headings": [],
                "links": [],
                "buttons": [],
                "forms": [],
                "content": "Page reading requires remote debugging. Start Brave using the desktop shortcut to enable live active tab inspection.",
            }

        page = self.current_page
        try:
            title = page.title()
            url = page.url

            page.wait_for_load_state("domcontentloaded", timeout=5000)

            headings = []
            for level in range(1, 4):
                elements = page.locator(f"h{level}").all()
                for el in elements[:10]:
                    text = el.inner_text().strip()
                    if text:
                        headings.append(f"H{level}: {text}")

            links = []
            link_elements = page.locator("a[href]").all()
            for el in link_elements[:20]:
                text = el.inner_text().strip()
                href = el.get_attribute("href")
                if text and href:
                    links.append(f"{text} -> {href}")

            buttons = []
            button_elements = page.locator("button, [role='button'], input[type='submit'], input[type='button']").all()
            for el in button_elements[:15]:
                text = el.inner_text().strip()
                if not text:
                    text = el.get_attribute("aria-label") or el.get_attribute("value") or ""
                if text:
                    buttons.append(text)

            forms = []
            form_elements = page.locator("input:not([type='hidden']), textarea, select").all()
            for el in form_elements[:15]:
                input_type = el.get_attribute("type") or "text"
                name = el.get_attribute("name") or el.get_attribute("id") or el.get_attribute("placeholder") or ""
                label_text = ""
                try:
                    el_id = el.get_attribute("id")
                    if el_id:
                        label = page.locator(f"label[for='{el_id}']")
                        if label.count() > 0:
                            label_text = label.first.inner_text().strip()
                except Exception:
                    pass
                forms.append(f"Field: name={name}, type={input_type}, label={label_text}")

            text = page.inner_text("body")
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            visible_text = "\n".join(lines[:100])
            if len(visible_text) > BROWSER_MAX_TEXT:
                visible_text = visible_text[:BROWSER_MAX_TEXT] + "\n[Content truncated...]"

            return {
                "title": title,
                "url": url,
                "headings": headings,
                "links": links,
                "buttons": buttons,
                "forms": forms,
                "content": visible_text,
            }

        except Exception as error:
            return {
                "title": "Error",
                "url": page.url,
                "headings": [],
                "links": [],
                "buttons": [],
                "forms": [],
                "content": f"Failed to read page: {error}",
            }

    def find_on_page(self, query: str) -> str:
        """Find relevant content on the current page matching the query."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Searching on page requires remote debugging. Start Brave with the desktop shortcut."

        page = self.current_page
        query_lower = query.lower()

        try:
            text = page.inner_text("body")
            lines = [line.strip() for line in text.split("\n") if line.strip()]

            matches = []
            for line in lines:
                if query_lower in line.lower():
                    matches.append(line)
                    if len(matches) >= 10:
                        break

            if not matches:
                return f"No matches found for '{query}' on this page."

            return "\n".join(matches[:10])

        except Exception as error:
            return f"Search failed: {error}"

    def click(self, target: str) -> str:
        """Click an element by visible text, role, or accessible name."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Clicking elements requires remote debugging. Start Brave with the desktop shortcut to enable page interaction."

        page = self.current_page

        try:
            # Track pages before click to detect new tabs
            pages_before = set(page for page in self._context.pages)

            locator = page.get_by_role("button", name=target, exact=False)
            if locator.count() > 0:
                locator.first.click()
                self._wait_after_click()
                self._maybe_switch_to_new_page(pages_before)
                return f"Clicked button: {target}"

            locator = page.get_by_role("link", name=target, exact=False)
            if locator.count() > 0:
                locator.first.click()
                self._wait_after_click()
                self._maybe_switch_to_new_page(pages_before)
                return f"Clicked link: {target}"

            locator = page.get_by_text(target, exact=False)
            if locator.count() > 0:
                locator.first.click()
                self._wait_after_click()
                self._maybe_switch_to_new_page(pages_before)
                return f"Clicked element: {target}"

            safe_target = target.replace("\\", "\\\\").replace("'", "\\'")
            locator = page.locator(f"[aria-label*='{safe_target}'], [title*='{safe_target}'], [alt*='{safe_target}']").first
            if locator.count() > 0:
                locator.click()
                self._wait_after_click()
                self._maybe_switch_to_new_page(pages_before)
                return f"Clicked element with label: {target}"

            return (f"Could not find a clickable element matching '{target}'. "
                    f"Try: scroll to find it, wait for page to load, or use find_on_page('{target}') to verify the text exists.")

        except Exception as error:
            return f"Click failed: {error}"

    def _wait_after_click(self) -> None:
        """Wait for navigation after a click without requiring full network idle."""
        page = self.current_page
        try:
            page.wait_for_load_state("domcontentloaded", timeout=BROWSER_NAVIGATION_TIMEOUT)
        except Exception:
            pass

    def _maybe_switch_to_new_page(self, pages_before: set) -> None:
        """Check if a new page was opened and switch to it."""
        try:
            pages_after = set(page for page in self._context.pages)
            new_pages = pages_after - pages_before
            if new_pages:
                self._current_page = next(iter(new_pages))
        except Exception:
            pass

    def type_text(self, target: str, text: str) -> str:
        """Type text into an input field."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Typing into fields requires remote debugging. Start Brave with the desktop shortcut to enable page interaction."

        page = self.current_page

        def try_fill(locator, description: str) -> str | None:
            """Try to fill a locator if it's an input/textarea/contenteditable."""
            try:
                if locator.count() > 0:
                    for i in range(locator.count()):
                        el = locator.nth(i)
                        tag_name = el.evaluate("el => el.tagName.toLowerCase()")
                        is_editable = el.evaluate("el => el.isContentEditable")
                        input_type = el.get_attribute("type") or ""
                        if tag_name in ("input", "textarea") and input_type not in ("hidden", "button", "submit", "reset", "checkbox", "radio", "file", "image"):
                            el.fill(text)
                            return f"Typed into {description}"
                        elif is_editable:
                            el.fill(text)
                            return f"Typed into {description} (contenteditable)"
            except Exception:
                pass
            return None

        # Try by label
        result = try_fill(page.get_by_label(target, exact=False), f"field '{target}'")
        if result:
            return result

        # Try by placeholder
        result = try_fill(page.get_by_placeholder(target, exact=False), f"placeholder '{target}'")
        if result:
            return result

        # Try by role textbox
        result = try_fill(page.get_by_role("textbox", name=target, exact=False), f"textbox '{target}'")
        if result:
            return result

        # Try by role searchbox
        result = try_fill(page.get_by_role("searchbox", name=target, exact=False), f"searchbox '{target}'")
        if result:
            return result

        # Try by name/id attributes
        safe_target = target.replace("\\", "\\\\").replace("'", "\\'")
        locator = page.locator(f"input[name*='{safe_target}'], input[id*='{safe_target}'], textarea[name*='{safe_target}'], textarea[id*='{safe_target}']")
        result = try_fill(locator, f"field matching '{target}'")
        if result:
            return result

        # Try any visible input/textarea
        locator = page.locator(f"input:not([type='hidden']):not([type='button']):not([type='submit']):not([type='reset']):not([type='checkbox']):not([type='radio']):not([type='file']):not([type='image']), textarea")
        result = try_fill(locator, "input field")
        if result:
            return result

        return (f"Could not find an input field matching '{target}'. "
                f"Try: scroll to find it, wait for page to load, or use find_on_page('{target}') to locate the field.")

    def press_key(self, key: str) -> str:
        """Press a keyboard key."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Keyboard control requires remote debugging. Start Brave with the desktop shortcut."

        page = self.current_page

        allowed_keys = {
            "Enter", "Escape", "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
            "PageUp", "PageDown", "Home", "End", "Backspace", "Delete", "Space",
            "Control", "Alt", "Shift", "Meta", "F1", "F2", "F3", "F4", "F5", "F6",
            "F7", "F8", "F9", "F10", "F11", "F12",
        }

        if key not in allowed_keys:
            return f"Key '{key}' not allowed. Allowed: {', '.join(sorted(allowed_keys))}"

        try:
            page.keyboard.press(key)
            return f"Pressed {key}"
        except Exception as error:
            return f"Press key failed: {error}"

    def scroll(self, direction: str, amount: int = 500) -> str:
        """Scroll the page."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            return "Scrolling requires remote debugging. Start Brave with the desktop shortcut."

        page = self.current_page

        if direction not in ("up", "down"):
            return "Direction must be 'up' or 'down'"

        if amount < 100 or amount > 5000:
            return "Scroll amount must be between 100 and 5000"

        try:
            if direction == "down":
                page.evaluate(f"window.scrollBy(0, {amount})")
            else:
                page.evaluate(f"window.scrollBy(0, -{amount})")
            return f"Scrolled {direction} by {amount} pixels"
        except Exception as error:
            return f"Scroll failed: {error}"

    def wait(self, seconds: float) -> str:
        """Wait for a specified number of seconds."""
        if seconds < 0.1 or seconds > BROWSER_MAX_WAIT_SECONDS:
            return f"Wait time must be between 0.1 and {BROWSER_MAX_WAIT_SECONDS} seconds"

        time.sleep(seconds)
        return f"Waited {seconds} seconds"

    def youtube_search(self, query: str, play_first: bool = True, index: int = 1) -> str:
        """Search YouTube and optionally play the first result."""
        self.ensure_initialized()

        # If in direct browser mode (Brave already running without CDP):
        if self._is_direct_browser or not self._context:
            videos = search_youtube_fast(query)
            if not videos:
                encoded_query = quote_plus(query.strip())
                search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
                self.navigate(search_url)
                return f"Opened YouTube search for '{query}' in your active browser."

            if not play_first:
                lines = ["Top YouTube results:"]
                for v in videos:
                    lines.append(f"  {v['index']}. {v['title']}")
                return "\n".join(lines)

            idx = max(1, min(index, len(videos)))
            selected = videos[idx - 1]
            self.navigate(selected["url"])
            return f"Playing: {selected['title']}"

        # Otherwise, in Playwright CDP mode:
        page = self.current_page
        try:
            encoded_query = quote_plus(query.strip())
            search_url = f"https://www.youtube.com/results?search_query={encoded_query}"

            nav_result = self.navigate(search_url)
            if "Failed" in nav_result or "Error" in nav_result:
                return f"Failed to navigate to YouTube search: {nav_result}"

            self.dismiss_overlays()
            try:
                page.wait_for_selector("a#video-title", timeout=8000)
            except Exception:
                pass

            video_elements = page.locator("a#video-title").all()
            if not video_elements:
                videos = search_youtube_fast(query)
                if not videos:
                    return "No video results found on YouTube."
                idx = max(1, min(index, len(videos)))
                selected = videos[idx - 1]
                video_url = selected["url"]
                title = selected["title"]
            else:
                videos = []
                for i, el in enumerate(video_elements[:5]):
                    t = el.get_attribute("title") or el.inner_text().strip()
                    h = el.get_attribute("href")
                    if t and h:
                        videos.append({"index": i + 1, "title": t, "href": h})
                if not videos:
                    return "No valid video results found on YouTube."
                idx = max(1, min(index, len(videos)))
                selected = videos[idx - 1]
                video_url = selected["href"]
                if video_url.startswith("/"):
                    video_url = f"https://www.youtube.com{video_url}"
                title = selected["title"]

            if not play_first:
                lines = ["Top YouTube results:"]
                for v in videos:
                    lines.append(f"  {v['index']}. {v['title']}")
                return "\n".join(lines)

            nav_result = self.navigate(video_url)
            if "Failed" in nav_result or "Error" in nav_result:
                return f"Failed to open video: {nav_result}"

            self.dismiss_overlays()
            # Ensure video starts playing without pausing if already playing
            try:
                page.wait_for_selector("video", timeout=5000)
                page.evaluate("""() => {
                    const v = document.querySelector('video');
                    if (v && v.paused) {
                        v.play().catch(() => {});
                    }
                }""")
            except Exception:
                pass

            return f"Playing: {title}"

        except Exception as error:
            return f"YouTube search failed: {error}"

    def dismiss_overlays(self) -> str:
        """Attempt to dismiss common cookie/consent overlays."""
        if self._is_direct_browser or not self._context:
            return "No overlays found to dismiss."

        page = self.current_page
        dismissed = 0

        for selector in BROWSER_OVERLAY_SELECTORS:
            try:
                locator = page.locator(selector).first
                if locator.count() > 0 and locator.is_visible():
                    locator.click()
                    page.wait_for_timeout(500)
                    dismissed += 1
            except Exception:
                continue

        if dismissed > 0:
            return f"Dismissed {dismissed} overlay(s)."
        return "No overlays found to dismiss."

    def _on_download(self, download) -> None:
        """Handle download event - save to download directory with filename sanitization."""
        try:
            raw_name = getattr(download, "suggested_filename", "") or "download"
            suggested_filename = Path(str(raw_name)).name or "download"
            BROWSER_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
            final_path = BROWSER_DOWNLOAD_DIR / suggested_filename
            counter = 1
            original_path = final_path
            while final_path.exists():
                stem = original_path.stem
                suffix = original_path.suffix
                final_path = BROWSER_DOWNLOAD_DIR / f"{stem} ({counter}){suffix}"
                counter += 1
            download.save_as(str(final_path))
            if not hasattr(self, "_downloads"):
                self._downloads = []
            self._downloads.append({
                "path": str(final_path),
                "filename": final_path.name,
                "url": getattr(download, "url", ""),
                "timestamp": time.monotonic(),
            })
        except Exception:
            pass

    def get_downloads(self) -> List[Dict[str, Any]]:
        """Get list of recent downloads."""
        if not hasattr(self, "_downloads"):
            return []
        return self._downloads[-20:]

    def wait_for_download(self, timeout: int = BROWSER_DOWNLOAD_TIMEOUT) -> str:
        """
        Wait for a download captured by the context download handler without deadlocking.
        Returns immediately if a new download already finished, otherwise pumps the Playwright
        event loop in short slices until a download arrives or the timeout expires.
        """
        if self._is_direct_browser or not self._context:
            return "Download tracking requires remote debugging."

        if not hasattr(self, "_downloads"):
            self._downloads = []
        if not hasattr(self, "_last_reported_download_idx"):
            self._last_reported_download_idx = 0

        # Return immediately if a download was already captured by _on_download after the trigger click
        if len(self._downloads) > self._last_reported_download_idx:
            latest = self._downloads[-1]
            self._last_reported_download_idx = len(self._downloads)
            return f"Download saved to: {latest['path']}"

        timeout_ms = max(200, min(int(timeout or BROWSER_DOWNLOAD_TIMEOUT), BROWSER_DOWNLOAD_TIMEOUT))
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        before_count = len(self._downloads)
        page = self.current_page

        try:
            while time.monotonic() < deadline:
                if len(self._downloads) > before_count:
                    latest = self._downloads[-1]
                    self._last_reported_download_idx = len(self._downloads)
                    return f"Download saved to: {latest['path']}"
                remaining_ms = max(50, min(200, int((deadline - time.monotonic()) * 1000)))
                page.wait_for_timeout(remaining_ms)

            if len(self._downloads) > before_count:
                latest = self._downloads[-1]
                self._last_reported_download_idx = len(self._downloads)
                return f"Download saved to: {latest['path']}"
            return f"No download completed within {timeout_ms / 1000.0:.1f}s."
        except Exception as error:
            return f"Download failed or timed out: {error}"

    def screenshot(self) -> str:
        """Take a screenshot of the current page."""
        self.ensure_initialized()
        if self._is_direct_browser or not self._context:
            raise RuntimeError("Browser screenshot requires remote debugging. Start Brave with the desktop shortcut.")

        page = self.current_page

        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
                screenshot_path = temp_file.name

            page.screenshot(path=screenshot_path, full_page=True)
            return screenshot_path
        except Exception as error:
            raise RuntimeError(f"Screenshot failed: {error}")

    def get_current_url(self) -> str:
        """Get the current page URL."""
        if self._is_direct_browser or not self._context:
            return "active_browser"
        page = self.current_page
        return page.url

    def is_initialized(self) -> bool:
        """Check if browser is initialized."""
        return self._initialized


# Global browser manager instance
_browser_manager: Optional[BrowserManager] = None


def get_browser_manager() -> BrowserManager:
    """Get the global browser manager instance."""
    global _browser_manager
    if _browser_manager is None:
        _browser_manager = BrowserManager()
    return _browser_manager


def initialize_browser() -> str:
    """Initialize the global browser manager."""
    return get_browser_manager().initialize()


def shutdown_browser() -> str:
    """Shutdown the global browser manager."""
    global _browser_manager
    if _browser_manager:
        result = _browser_manager.shutdown()
        _browser_manager = None
        return result
    return "Browser not running."