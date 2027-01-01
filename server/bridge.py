"""
Thread-safe WebSocket Bridge for Yum AI Companion.
Enables real-time bi-directional communication between the Python AI engine
and the Electron Dynamic Island desktop interface.
"""

import asyncio
import json
import logging
import queue
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Optional, Set, Dict, Any, Callable

from config import PROJECT_ROOT

TOKEN_FILE = PROJECT_ROOT / "data" / ".bridge_token"

try:
    import websockets
    from websockets.asyncio.server import serve, ServerConnection as WebSocketServerProtocol
except ImportError:
    websockets = None
    WebSocketServerProtocol = Any

# Only Electron renderer (file:// pages send "null"/"file://") or non-browser clients (empty/no Origin)
ALLOWED_ORIGINS = [None, "", "null", re.compile(r"^file://(/.*)?$")]
VOICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("YumBridge")
logging.getLogger("websockets.server").setLevel(logging.ERROR)


class YumBridge:
    """
    Asynchronous WebSocket server that bridges the Python backend and Electron HUD.
    Runs inside a dedicated daemon thread to avoid blocking audio or LLM pipelines.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 8765):
        self.host = host
        self.port = port
        self.clients: Set[WebSocketServerProtocol] = set()
        self.authenticated_clients: Set[WebSocketServerProtocol] = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self.thread: Optional[threading.Thread] = None
        self.running = False

        # Session authentication token
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.auth_token = secrets.token_hex(16)
        try:
            TOKEN_FILE.write_text(self.auth_token, encoding="utf-8")
        except Exception as e:
            logger.warning(f"Failed to write bridge token: {e}")

        # Internal state
        self.current_state = "idle"
        self.state_details: Dict[str, Any] = {}

        # Queues & events for thread synchronization
        self.text_input_queue: queue.Queue = queue.Queue()
        self.wake_event = threading.Event()
        self.cancel_event = threading.Event()
        self.shutdown_event = threading.Event()

        # Confirmation resolution
        self.pending_confirmation_event = threading.Event()
        self.confirmation_result: Optional[bool] = None

        # Audio level throttling (max 20 packets/sec for performance)
        self._last_audio_emit_time = 0.0

        # Model routing mode: 'fast' (Chat Mode) vs 'brain' (Deep Agent Mode) - Qwen 3.5 9B
        self.model_mode: str = "fast"

        # Optional callbacks wired by runtime orchestrator
        self.on_area_ask: Optional[Callable[[Dict[str, Any]], None]] = None

    def start(self) -> bool:
        """Start the WebSocket server in a background daemon thread."""
        if self.running:
            return True

        if websockets is None:
            logger.warning("websockets package not installed. Bridge disabled.")
            return False

        self.running = True
        self.thread = threading.Thread(target=self._run_server, daemon=True, name="YumBridgeThread")
        self.thread.start()
        time.sleep(0.1)  # Allow loop to initialize
        logger.info(f"YumBridge started at ws://{self.host}:{self.port}")
        return True

    def _run_server(self):
        """Dedicated asyncio event loop for WebSocket connections."""
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        async def handler(websocket: WebSocketServerProtocol):
            self.clients.add(websocket)
            logger.info(f"Client connected: {websocket.remote_address}")

            try:
                async for raw_message in websocket:
                    try:
                        data = json.loads(raw_message)
                        if not isinstance(data, dict):
                            continue
                        # Offload blocking work (subprocess/SQLite/PortAudio) off the event loop
                        await asyncio.to_thread(self._handle_client_message, data, websocket)
                    except json.JSONDecodeError:
                        logger.warning(f"Invalid JSON received: {raw_message}")
                    except Exception as err:
                        logger.error(f"Error handling message: {err}")
            except websockets.exceptions.ConnectionClosed:
                pass
            finally:
                self.clients.discard(websocket)
                self.authenticated_clients.discard(websocket)
                logger.info("Client disconnected")

        async def main():
            self._stop_event = asyncio.Event()
            async with serve(handler, self.host, self.port, origins=ALLOWED_ORIGINS):
                if self.running:
                    await self._stop_event.wait()

        try:
            self.loop.run_until_complete(main())
        except Exception as e:
            logger.error(f"Bridge loop error: {e}")

    def _handle_client_message(self, data: Dict[str, Any], websocket: Optional[Any] = None):
        """Handle messages received from the Electron desktop frontend."""
        msg_type = str(data.get("type") or "").upper()

        # Handle authentication if token is provided
        if msg_type == "AUTH":
            token = data.get("token")
            if websocket and isinstance(token, str) and secrets.compare_digest(
                token.encode("utf-8"), self.auth_token.encode("utf-8")
            ):
                self.authenticated_clients.add(websocket)
                self.send_to(websocket, {"type": "AUTH_SUCCESS"})
                self.send_to(websocket, {
                    "type": "INITIAL_STATE",
                    "state": self.current_state,
                    "details": self.state_details,
                    "model_mode": self.model_mode,
                    "timestamp": time.time(),
                })
                self.send_to(websocket, self._build_app_info_payload())
            else:
                logger.warning("Bridge AUTH failed: invalid token")
            return

        # Enforce authentication for every websocket client (no loopback bypass)
        if websocket and websocket not in self.authenticated_clients:
            remote_ip = (getattr(websocket, "remote_address", None) or [None])[0]
            logger.warning(f"Unauthorized bridge message rejected from {remote_ip}: {msg_type}")
            return

        if msg_type == "TEXT_INPUT":
            text = (data.get("text") or "").strip()
            if text:
                logger.info(f"Received text input from UI: {text}")
                self.text_input_queue.put(text)

        elif msg_type == "TRIGGER_WAKE":
            logger.info("Wake word triggered manually from UI")
            self.wake_event.set()

        elif msg_type == "CONFIRM_ACTION":
            approved = bool(data.get("approved", False))
            logger.info(f"Action confirmation received: {approved}")
            self.confirmation_result = approved
            self.pending_confirmation_event.set()

        elif msg_type == "INTERRUPT":
            logger.info("Interrupt signal received from UI")
            self.cancel_event.set()
            try:
                from audio.tts import stop_speaking
                stop_speaking()
            except Exception as err:
                logger.debug(f"Error stopping TTS on interrupt: {err}")
            self.emit_state("idle")

        elif msg_type == "CANCEL":
            logger.info("Cancel signal received from UI")
            self.cancel_event.set()
            try:
                from audio.tts import stop_speaking
                stop_speaking()
            except Exception:
                pass

        elif msg_type == "SHUTDOWN":
            logger.info("Shutdown signal received from UI")
            self.cancel_event.set()
            self.confirmation_result = False
            self.pending_confirmation_event.set()
            self.shutdown_event.set()
            try:
                from audio.tts import stop_speaking
                stop_speaking()
            except Exception:
                pass

        elif msg_type == "GET_APP_INFO":
            self.send_to(websocket, self._build_app_info_payload())

        elif msg_type == "GET_SETTINGS":
            try:
                from audio.recorder import get_available_microphones, _custom_input_device_idx
                from audio.tts import get_voices_metadata, get_active_voice
                from setup_autostart import is_autostart_enabled
                import config
                self.send_to(websocket, {
                    "type": "SETTINGS_DATA",
                    "input_devices": get_available_microphones(),
                    "current_device_index": _custom_input_device_idx,
                    "voices": get_voices_metadata(),
                    "current_voice": get_active_voice(),
                    "model_mode": self.model_mode,
                    "fast_model": config.OLLAMA_FAST_MODEL,
                    "brain_model": config.OLLAMA_BRAIN_MODEL,
                    "oww_threshold": config.OWW_THRESHOLD,
                    "autostart_enabled": is_autostart_enabled(),
                })
            except Exception as err:
                logger.error(f"Error fetching settings: {err}")

        elif msg_type == "SET_VOICE":
            voice = str(data.get("voice") or "").strip()
            if voice:
                if not VOICE_ID_RE.match(voice):
                    logger.warning(f"Rejected SET_VOICE with invalid voice syntax: {voice!r}")
                    return
                try:
                    from audio.tts import set_active_voice, VOICE_OPTIONS, EDGE_VOICE_OPTIONS, GEMINI_VOICE_OPTIONS
                    allowed = {v["id"] for v in (*VOICE_OPTIONS, *EDGE_VOICE_OPTIONS, *GEMINI_VOICE_OPTIONS)}
                    if voice not in allowed:
                        logger.warning(f"Rejected SET_VOICE with non-allowlisted voice: {voice!r}")
                        return
                    set_active_voice(voice)
                    # Also persist GEMINI_TTS_VOICE to .env and update active Live call if wired
                    import config
                    if config.LLM_PROVIDER in ("gemini_live", "gemini"):
                        config.GEMINI_TTS_VOICE = voice
                        env_path = config.PROJECT_ROOT / ".env"
                        if env_path.is_file():
                            env_text = env_path.read_text(encoding="utf-8")
                            if re.search(r"(?m)^GEMINI_TTS_VOICE=", env_text):
                                env_text = re.sub(r"(?m)^GEMINI_TTS_VOICE=.*$", f"GEMINI_TTS_VOICE={voice}", env_text)
                            else:
                                env_text = env_text.rstrip() + f"\nGEMINI_TTS_VOICE={voice}\n"
                            env_path.write_text(env_text, encoding="utf-8")
                    cb = getattr(self, "on_voice_change", None)
                    if callable(cb):
                        cb(voice)
                    self.broadcast({"type": "VOICE_CHANGED", "voice": voice})
                except Exception as err:
                    logger.error(f"Error setting voice: {err}")

        elif msg_type == "SET_INPUT_DEVICE":
            dev_idx = data.get("device_index")
            try:
                from audio.recorder import set_custom_microphone_device
                from wake_word import get_active_wake_listener
                set_custom_microphone_device(int(dev_idx) if dev_idx is not None else None)
                listener = get_active_wake_listener()
                if listener:
                    listener.switch_microphone()
                self.broadcast({"type": "INPUT_DEVICE_CHANGED", "device_index": dev_idx})
            except Exception as err:
                logger.error(f"Error setting input device: {err}")

        elif msg_type == "GET_TODOS":
            try:
                from tools.todo_tools import get_all_todos_data
                self.send_to(websocket, {"type": "TODOS_DATA", "todos": get_all_todos_data()})
            except Exception as err:
                logger.error(f"Error fetching todos: {err}")

        elif msg_type == "ADD_TODO":
            task = (data.get("task") or "").strip()
            due = (data.get("due_date") or "today").strip()
            if task:
                try:
                    from tools.todo_tools import add_todo, get_all_todos_data
                    add_todo(task, due_date=due)
                    self.broadcast({"type": "TODOS_DATA", "todos": get_all_todos_data()})
                except Exception as err:
                    logger.error(f"Error adding todo: {err}")

        elif msg_type == "COMPLETE_TODO":
            task_id = data.get("id")
            if task_id is not None:
                try:
                    from tools.todo_tools import complete_todo, get_all_todos_data
                    complete_todo(str(task_id))
                    self.broadcast({"type": "TODOS_DATA", "todos": get_all_todos_data()})
                except Exception as err:
                    logger.error(f"Error completing todo: {err}")

        elif msg_type == "DELETE_TODO":
            task_id = data.get("id")
            if task_id is not None:
                try:
                    from tools.todo_tools import delete_todo, get_all_todos_data
                    delete_todo(str(task_id))
                    self.broadcast({"type": "TODOS_DATA", "todos": get_all_todos_data()})
                except Exception as err:
                    logger.error(f"Error deleting todo: {err}")

        elif msg_type == "GET_MEMORIES":
            try:
                from memory import get_memory_store
                mem = get_memory_store()
                facts = [
                    {"key": f.key, "value": f.value, "confidence": f.confidence, "source": f.source, "updated_at": f.updated_at}
                    for f in mem.get_all_facts()
                ]
                self.send_to(websocket, {"type": "MEMORIES_DATA", "facts": facts})
            except Exception as err:
                logger.error(f"Error fetching memories: {err}")

        elif msg_type == "DELETE_MEMORY":
            key = (data.get("key") or "").strip()
            if key:
                try:
                    from memory import get_memory_store
                    mem = get_memory_store()
                    mem.delete_fact(key)
                    facts = [
                        {"key": f.key, "value": f.value, "confidence": f.confidence, "source": f.source, "updated_at": f.updated_at}
                        for f in mem.get_all_facts()
                    ]
                    self.broadcast({"type": "MEMORIES_DATA", "facts": facts})
                except Exception as err:
                    logger.error(f"Error deleting memory: {err}")

        elif msg_type == "GET_TIMERS":
            try:
                from tools.scheduler_tools import list_active_timers_and_reminders
                self.broadcast({"type": "TIMERS_DATA", "text": list_active_timers_and_reminders()})
            except Exception as err:
                logger.error(f"Error fetching timers: {err}")

        elif msg_type == "GET_AUTOSTART_STATUS":
            try:
                from setup_autostart import is_autostart_enabled
                enabled = is_autostart_enabled()
            except Exception:
                enabled = False
            self.broadcast({"type": "AUTOSTART_STATUS", "enabled": enabled})

        elif msg_type == "TOGGLE_AUTOSTART":
            try:
                from setup_autostart import is_autostart_enabled, enable_autostart, disable_autostart
                if is_autostart_enabled():
                    disable_autostart()
                    enabled = False
                else:
                    enable_autostart()
                    enabled = True
            except Exception as err:
                logger.error(f"Autostart toggle error: {err}")
                enabled = False
            self.broadcast({"type": "AUTOSTART_STATUS", "enabled": enabled})

        elif msg_type in ("SET_MODEL_MODE", "SET_MODEL"):
            mode = (data.get("mode") or "fast").strip().lower()
            if mode in ("fast", "brain", "auto"):
                self.model_mode = mode
                logger.info(f"Model mode switched to: {mode}")
                self.broadcast({"type": "MODEL_MODE_CHANGED", "mode": self.model_mode})

        elif msg_type == "GET_MODEL_MODE":
            self.broadcast({"type": "MODEL_MODE_CHANGED", "mode": self.model_mode})

        elif msg_type == "AREA_ASK":
            rect = data.get("rect")
            cb = getattr(self, "on_area_ask", None)
            if callable(cb) and isinstance(rect, dict):
                try:
                    cb(rect)
                except Exception as err:
                    logger.error(f"Error handling AREA_ASK: {err}")

    def _build_app_info_payload(self) -> Dict[str, Any]:
        """Build the app_info WebSocket payload from version metadata and config."""
        import config
        from version import APP_NAME, APP_VERSION, BUILD_CHANNEL

        return {
            "type": "app_info",
            "name": APP_NAME,
            "version": APP_VERSION,
            "channel": BUILD_CHANNEL,
            "llm_provider": config.LLM_PROVIDER,
            "tts_provider": config.TTS_PROVIDER,
            "mic_enabled": config.MIC_ENABLED,
            "user_name": config.USER_NAME,
        }

    def send_to(self, websocket: Optional[Any], payload: Dict[str, Any]):
        """Send a JSON message to a single client (falls back to broadcast for internal callers)."""
        if websocket is None:
            self.broadcast(payload)
            return
        if not self.running or not self.loop:
            return

        async def _send_one():
            try:
                await websocket.send(json.dumps(payload))
            except Exception:
                self.clients.discard(websocket)
                self.authenticated_clients.discard(websocket)

        try:
            asyncio.run_coroutine_threadsafe(_send_one(), self.loop)
        except Exception as err:
            logger.debug(f"Unicast error: {err}")

    def broadcast(self, payload: Dict[str, Any]):
        """Broadcast a JSON message to all authenticated clients."""
        if not self.running or not self.loop or not self.authenticated_clients:
            return

        message = json.dumps(payload)

        async def _send_all():
            dead_clients = set()
            for client in list(self.authenticated_clients):
                try:
                    await client.send(message)
                except Exception:
                    dead_clients.add(client)
            self.clients.difference_update(dead_clients)
            self.authenticated_clients.difference_update(dead_clients)

        try:
            asyncio.run_coroutine_threadsafe(_send_all(), self.loop)
        except Exception as err:
            logger.debug(f"Broadcast error: {err}")

    # ============================================================
    # PUBLIC HIGH-LEVEL EVENT API
    # ============================================================

    def emit_state(self, state: str, details: Optional[Dict[str, Any]] = None):
        """
        Notify UI of state changes.
        States: 'idle', 'listening', 'transcribing', 'thinking', 'executing_tool', 'speaking', 'confirmation'
        """
        self.current_state = state
        self.state_details = details or {}
        self.broadcast({
            "type": "STATE_CHANGED",
            "state": state,
            "details": self.state_details,
            "timestamp": time.time(),
        })

    def emit_audio_level(self, rms_level: float, peak_level: float = 0.0):
        """Stream normalized audio level (0.0 to 1.0) for live waveform visualizer (20Hz limit)."""
        now = time.monotonic()
        if now - self._last_audio_emit_time < 0.05:  # Max 20 Hz
            return
        self._last_audio_emit_time = now

        # Normalize level smoothly for UI bars
        norm_rms = min(1.0, max(0.0, rms_level * 5.0))
        self.broadcast({
            "type": "AUDIO_LEVEL",
            "rms": norm_rms,
            "peak": min(1.0, peak_level),
        })

    def emit_transcription(self, user_text: str, source: str = "voice"):
        """Emit recognized speech text from STT or typed input."""
        self.broadcast({
            "type": "TRANSCRIPTION",
            "text": user_text,
            "source": source,
            "timestamp": time.time(),
        })

    def emit_tool_event(self, tool_name: str, status: str, details: str = ""):
        """Emit tool execution progress (e.g. 'launching_browser', 'reading_screen')."""
        self.broadcast({
            "type": "TOOL_EVENT",
            "tool": tool_name,
            "status": status,
            "details": details,
            "timestamp": time.time(),
        })

    def emit_assistant_response(self, text: str):
        """Emit final response text generated by Yum."""
        self.broadcast({
            "type": "ASSISTANT_RESPONSE",
            "text": text,
            "timestamp": time.time(),
        })

    def emit_confirmation_request(self, action_description: str, timeout_seconds: float = 90.0):
        """Request visual confirmation on the HUD."""
        self.confirmation_result = None
        self.pending_confirmation_event.clear()
        self.emit_state("confirmation", {
            "message": action_description,
            "timeout": timeout_seconds,
        })

    def emit_card(self, title: str, content: str, card_type: str = "info", meta: Optional[dict] = None):
        """Emit a rich preview card for display in the Dynamic Island HUD."""
        self.broadcast({
            "type": "CARD",
            "title": title,
            "content": content,
            "card_type": card_type,
            "meta": meta or {},
            "timestamp": time.time(),
        })

    def emit_overlay(self, action: str, payload: Optional[Dict[str, Any]] = None):
        """Emit a screen draw/highlight command to the transparent desktop overlay."""
        msg = {"type": "OVERLAY", "action": action, "timestamp": time.time()}
        if payload:
            msg.update(payload)
        self.broadcast(msg)

    def wait_for_confirmation(self, timeout_seconds: float = 90.0) -> Optional[bool]:
        """Block until user confirms/cancels via UI or timeout occurs."""
        got_event = self.pending_confirmation_event.wait(timeout=timeout_seconds)
        if got_event:
            res = self.confirmation_result
            self.pending_confirmation_event.clear()
            self.confirmation_result = None
            return res
        return None

    def get_queued_text_input(self, timeout: float = 0.0) -> Optional[str]:
        """Retrieve queued text input sent from desktop quick-chat."""
        try:
            return self.text_input_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def check_wake_triggered(self) -> bool:
        """Check and clear manual wake trigger from UI."""
        if self.wake_event.is_set():
            self.wake_event.clear()
            return True
        return False

    def get_model_mode(self) -> str:
        """Return active model routing mode: 'fast' or 'brain'."""
        return self.model_mode

    def set_model_mode(self, mode: str):
        """Set active model routing mode and notify clients."""
        mode = mode.strip().lower()
        if mode in ("fast", "brain", "auto"):
            self.model_mode = mode
            self.broadcast({"type": "MODEL_MODE_CHANGED", "mode": self.model_mode})

    def stop(self):
        """Shutdown the bridge server."""
        self.running = False
        if self.loop and self._stop_event and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._stop_event.set)


# Global singleton instance
_BRIDGE_INSTANCE: Optional[YumBridge] = None


def get_bridge() -> YumBridge:
    global _BRIDGE_INSTANCE
    if _BRIDGE_INSTANCE is None:
        _BRIDGE_INSTANCE = YumBridge()
    return _BRIDGE_INSTANCE


def start_bridge(host: str = "127.0.0.1", port: int = 8765) -> YumBridge:
    global _BRIDGE_INSTANCE
    if _BRIDGE_INSTANCE is None:
        _BRIDGE_INSTANCE = YumBridge(host=host, port=port)
    _BRIDGE_INSTANCE.start()
    return _BRIDGE_INSTANCE
