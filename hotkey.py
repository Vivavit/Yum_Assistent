"""
Global Hotkey Listener for Yum AI Companion.
Listens for Win + Alt (and Alt + Y) globally across Windows to wake Yum and start listening.
Uses low-overhead Win32 GetAsyncKeyState polling in a daemon thread.
On Linux, global hotkeys are managed by the Electron desktop app.
"""

import ctypes
import os
import sys
import threading
import time
from typing import Callable, Optional

# Win32 Virtual Key Codes
VK_LWIN = 0x5B      # Left Windows key
VK_RWIN = 0x5C      # Right Windows key
VK_MENU = 0x12      # Either Alt key
VK_LMENU = 0xA4     # Left Alt key
VK_RMENU = 0xA5     # Right Alt key
VK_KEY_Y = 0x59     # 'Y' key
VK_NONAME = 0xE8    # Unassigned virtual key used to neutralize Start Menu chord


class HotkeyListener:
    """
    Background daemon thread that polls keyboard hardware state
    to detect Win + Alt (and optional Alt + Y) without blocking or lagging the OS.
    """

    def __init__(
        self,
        on_wake: Callable[[], None],
        poll_interval: float = 0.025,
        cooldown: float = 0.8,
        enable_alt_y: bool = True,
    ):
        self.on_wake = on_wake
        self.poll_interval = poll_interval
        self.cooldown = cooldown
        self.enable_alt_y = enable_alt_y

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._triggered = False
        self._last_trigger_time = 0.0
        self._user32 = None

        if sys.platform == "win32":
            windll = getattr(ctypes, "windll", None)
            if windll is not None:
                try:
                    self._user32 = windll.user32
                except Exception as e:
                    print(f"[HOTKEY] Failed to load user32.dll: {e}")

    def _is_key_pressed(self, vk: int) -> bool:
        if not self._user32:
            return False
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def _suppress_start_menu(self) -> None:
        """
        Send a benign unassigned virtual key (0xE8) event to signal to Windows
        that the Windows key was part of a shortcut chord, preventing the
        Windows Start menu from inadvertently opening when Win is released.
        """
        if self._user32:
            try:
                self._user32.keybd_event(VK_NONAME, 0, 0, 0)
                self._user32.keybd_event(VK_NONAME, 0, 2, 0)  # KEYEVENTF_KEYUP = 2
            except Exception:
                pass

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if not self._user32:
                    time.sleep(1.0)
                    continue

                # Check Win key (Left or Right)
                win_down = self._is_key_pressed(VK_LWIN) or self._is_key_pressed(VK_RWIN)
                # Check Alt key (Left, Right, or either)
                alt_down = self._is_key_pressed(VK_MENU)

                # Check Win + Alt combination
                win_alt_combo = win_down and alt_down

                # Optionally also support Alt + Y
                alt_y_combo = False
                if self.enable_alt_y and alt_down:
                    alt_y_combo = self._is_key_pressed(VK_KEY_Y)

                is_active_combo = win_alt_combo or alt_y_combo

                now = time.time()
                if is_active_combo:
                    if not self._triggered and (now - self._last_trigger_time > self.cooldown):
                        self._triggered = True
                        self._last_trigger_time = now

                        # If Win key was involved, prevent Start Menu popup
                        if win_down:
                            self._suppress_start_menu()

                        combo_name = "Win + Alt" if win_alt_combo else "Alt + Y"
                        print(f"\n[HOTKEY] {combo_name} detected! Waking up Yum...")

                        try:
                            self.on_wake()
                        except Exception as e:
                            print(f"[HOTKEY] Error in wake callback: {e}")
                else:
                    # Reset trigger state once keys are released
                    if not win_down and not alt_down:
                        self._triggered = False

            except Exception:
                # Catch any unexpected errors so the thread keeps running
                pass

            time.sleep(self.poll_interval)

    def start(self) -> bool:
        """Start the background hotkey listener."""
        if sys.platform.startswith("linux"):
            print(
                "[HOTKEY] Global hotkeys (Alt+Y, Super+Alt+Space, Ctrl+Shift+Space, Ctrl+Shift+A) "
                "are handled by the Electron desktop app on Linux."
            )
            return False

        if sys.platform != "win32" or not self._user32:
            print("[HOTKEY] Native Python hotkey polling is only supported on Windows.")
            return False

        if self._thread and self._thread.is_alive():
            return True

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            daemon=True,
            name="YumHotkeyListener",
        )
        self._thread.start()
        print("[HOTKEY] Global shortcut registered: Win + Alt (Wake up Yum)")
        return True

    def stop(self) -> None:
        """Stop the background hotkey listener."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
