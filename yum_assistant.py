"""
Yum AI Companion - Voice-Enabled Desktop AI Assistant
Primary entry point and runtime orchestrator.
"""

import logging
from logging.handlers import RotatingFileHandler
import os
import threading
import time
from datetime import datetime
from typing import Optional

from config import (
    PROJECT_ROOT,
    USER_NAME,
    LLM_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_LIVE_MODEL,
    GEMINI_TTS_VOICE,
    TTS_PROVIDER,
    MIC_ENABLED,
    OLLAMA_URL,
    OLLAMA_MODEL,
    OLLAMA_FAST_MODEL,
    OLLAMA_BRAIN_MODEL,
    OLLAMA_KEEP_ALIVE,
    OWW_ENABLED,
    HOTKEY_ENABLED,
    MEMORY_ENABLED,
    MAX_HISTORY_MESSAGES,
    MAX_TOOL_RESULT_CHARS,
    MAX_CONTEXT_FACTS,
    SUMMARY_INTERVAL,
    STUDY_IDLE_MINUTES,
    INPUT_DEVICE_NAME_HINT,
    WHISPER_FALLBACK_ENABLED,
)
from audio import (
    record_audio,
    transcribe,
    speak,
    speak_acknowledgment,
    stop_speaking,
    is_speaking,
    get_kokoro,
    get_whisper,
    StreamingSpeechPlayer,
)
from llm import (
    SYSTEM_PROMPT,
    prune_history,
    chat_with_llm,
)
from llm.history import sanitize_untrusted_text
from llm.live_session import GeminiLiveCall
from tools import (
    TOOLS,
    TOOL_HANDLERS,
    audit_tool_event,
)
from tools.router import route_direct_command, resolve_ui_confirmation
from tools.scheduler_tools import start_scheduler_daemon
from wake_word import WakeWordListener
from hotkey import HotkeyListener
from memory import (
    initialize_memory,
    get_memory_store,
    shutdown_memory,
)
from browser_manager import (
    initialize_browser,
    shutdown_browser,
)
from server import start_bridge


def _configure_engine_logging() -> logging.Logger:
    """Configure rotating file logging (5MB x 3) for engine runtime logs."""
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("yum.engine")
    if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(
            log_dir / "yum_engine.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    return logger


def _acquire_single_instance_lock():
    """Hold a localhost socket lock so duplicate yum_assistant.py launches exit immediately."""
    import socket

    lock_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock_sock.bind(("127.0.0.1", 48765))
        lock_sock.listen(1)
        return lock_sock
    except OSError:
        lock_sock.close()
        return None


def main():
    _instance_lock = _acquire_single_instance_lock()
    if _instance_lock is None:
        print("[YUM] Another Yum engine instance is already running — exiting duplicate.")
        return

    engine_logger = _configure_engine_logging()
    engine_logger.info("Yum engine starting (provider=%s)", LLM_PROVIDER)

    # Start desktop WebSocket bridge for Dynamic Island HUD
    bridge = start_bridge()
    bridge.emit_state("idle")
    history_lock = threading.Lock()
    history = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]

    # Initialize memory store
    memory = None
    session_id = None
    turn_count = 0
    memory_enabled = MEMORY_ENABLED
    if memory_enabled:
        if initialize_memory():
            memory = get_memory_store()
            session_id = memory.get_session_id_for_context()
            print(f"Memory initialized. Session ID: {session_id}")

            # Start autonomous self-study daemon (indexes notes & reflects during idle time)
            def study_loop():
                idle_seconds = max(60, STUDY_IDLE_MINUTES * 60)
                while True:
                    time.sleep(idle_seconds)
                    try:
                        learned = memory.reflect_and_grow()
                        if learned > 0:
                            print(f"\n[SELF-STUDY] Yum consolidated {learned} new knowledge items.")
                    except Exception as err:
                        print(f"[SELF-STUDY] Error during reflection: {err}")

            study_worker = threading.Thread(target=study_loop, daemon=True, name="YumSelfStudy")
            study_worker.start()
            print(f"Self-study daemon started (idle cycle: {STUDY_IDLE_MINUTES} min).")
        else:
            print("Memory initialization failed. Continuing without persistent memory.")
            memory_enabled = False

    print("Initializing browser (background)...")
    threading.Thread(target=lambda: print(initialize_browser()), daemon=True, name="YumBrowserInit").start()

    # Start proactive system monitor daemon
    def system_monitor_loop():
        import psutil
        cpu_warning_sent = False
        battery_warning_sent = False
        while True:
            time.sleep(60)
            try:
                # Check CPU non-blocking
                cpu_usage = psutil.cpu_percent(interval=None)
                if cpu_usage > 95:
                    if not cpu_warning_sent:
                        warning = f"Sir, system CPU usage is currently peaking at {int(cpu_usage)} percent."
                        print(f"\n[SYSTEM MONITOR] {warning}")
                        bridge.emit_state("speaking", {"text": warning})
                        speak(warning)
                        bridge.emit_state("idle")
                        cpu_warning_sent = True
                else:
                    if cpu_usage < 60:
                        cpu_warning_sent = False # Reset if CPU normalizes

                # Check Battery
                if hasattr(psutil, "sensors_battery"):
                    battery = psutil.sensors_battery()
                    if battery and battery.percent < 20 and not battery.power_plugged:
                        if not battery_warning_sent:
                            warning = f"Just a heads up, your laptop battery is down to {int(battery.percent)} percent."
                            print(f"\n[SYSTEM MONITOR] {warning}")
                            bridge.emit_state("speaking", {"text": warning})
                            speak(warning)
                            bridge.emit_state("idle")
                            battery_warning_sent = True
                    elif battery and battery.power_plugged:
                        battery_warning_sent = False
            except Exception as e:
                print(f"[SYSTEM MONITOR] Error: {e}")

    monitor_worker = threading.Thread(target=system_monitor_loop, daemon=True, name="YumSysMonitor")
    monitor_worker.start()
    print("Proactive system monitor started.")

    # Start background timers and reminders daemon
    start_scheduler_daemon()

    # Persistent Gemini Live session (when gemini_live provider is active)
    live_session = None
    if LLM_PROVIDER == "gemini_live" and GEMINI_API_KEY:
        live_session = GeminiLiveCall(
            bridge=bridge,
            history=history,
            voice_name=GEMINI_TTS_VOICE,
            memory_context_fn=lambda q="": (
                memory.build_context(session_id, max_facts=MAX_CONTEXT_FACTS, query=q)
                if (memory_enabled and memory and session_id) else None
            ),
            on_turn_saved=lambda u, a: (
                memory.save_conversation(session_id, u, a)
                if (memory_enabled and memory and session_id and u and a) else None
            ),
        )
        bridge.on_voice_change = live_session.set_voice

    def handle_area_ask(rect: dict):
        def _worker():
            import base64
            import io
            from PIL import Image
            from tools.vision_tools import capture_screenshot, _analyze_image_b64

            bridge.emit_state("thinking")
            screenshot_path = None
            handed_to_live = False
            try:
                screenshot_path = capture_screenshot()
                with Image.open(screenshot_path) as img:
                    img_w, img_h = img.size
                    win_w = float(rect.get("winW") or 0)
                    win_h = float(rect.get("winH") or 0)
                    scale_x = (img_w / win_w) if win_w > 0 else 1.0
                    scale_y = (img_h / win_h) if win_h > 0 else 1.0

                    rx = float(rect.get("x") or 0)
                    ry = float(rect.get("y") or 0)
                    rw = float(rect.get("width") or 0)
                    rh = float(rect.get("height") or 0)

                    left = max(0, min(img_w - 1, int(round(rx * scale_x))))
                    top = max(0, min(img_h - 1, int(round(ry * scale_y))))
                    right = max(left + 1, min(img_w, int(round((rx + rw) * scale_x))))
                    bottom = max(top + 1, min(img_h, int(round((ry + rh) * scale_y))))

                    cropped = img.crop((left, top, right, bottom))
                    cropped.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                    buffer = io.BytesIO()
                    cropped.convert("RGB").save(buffer, format="JPEG", quality=85)
                    encoded_image = base64.b64encode(buffer.getvalue()).decode("ascii")

                prompt = (
                    "Explain what is in this selected area of the screen concisely. "
                    "If it shows code, an error, or UI, explain what it means and what to do next."
                )
                answer = _analyze_image_b64(encoded_image, prompt, "the selected area")
                bridge.emit_card(
                    title="Selected Area",
                    content=answer,
                    card_type="vision",
                    meta={"rect": rect, "full_text": answer},
                )

                if live_session is not None and live_session.is_active():
                    handed_to_live = True
                    live_session.send_text(f"Note from selected screen area: {answer}")
                else:
                    print(f"\n[AREA ASK] {answer}")
                    speak(answer)
            except Exception as err:
                err_msg = f"I couldn't analyze that selected area: {err}"
                print(f"\n[AREA ASK] {err_msg}")
                bridge.emit_card("Selected Area", err_msg, card_type="error")
            finally:
                if screenshot_path:
                    try:
                        os.remove(screenshot_path)
                    except OSError:
                        pass
                if not handed_to_live:
                    bridge.emit_state("idle")

        threading.Thread(target=_worker, daemon=True, name="YumAreaAsk").start()

    bridge.on_area_ask = handle_area_ask

    # Warm up Kokoro TTS engine only when using Kokoro
    if TTS_PROVIDER == "kokoro":
        get_kokoro()

    # Initialize wake word listener (skipped when MIC_ENABLED=false)
    wake_listener = None
    if MIC_ENABLED and OWW_ENABLED:
        def on_wake():
            pass  # The wake event is handled via the listener's internal event

        def on_error(error: Exception):
            print(f"Wake word error: {error}")

        wake_listener = WakeWordListener(
            on_wake=on_wake,
            on_error=on_error,
            speak_acknowledgment=speak_acknowledgment,
        )

        if wake_listener.initialize():
            if wake_listener.start():
                print(f"Wake word listener started. Say \"{wake_listener.wake_name}\" to activate.")
            else:
                print("Failed to start wake word listener. Falling back to push-to-talk.")
                wake_listener = None
        else:
            print("Wake word initialization failed. Falling back to push-to-talk.")
            wake_listener = None

    # Initialize global hotkey listener (Win + Alt / Alt + Y)
    hotkey_listener = None
    if HOTKEY_ENABLED:
        def on_hotkey_wake():
            if live_session is not None:
                bridge.wake_event.set()
                return
            if is_speaking():
                stop_speaking()
            if bridge.current_state in ("listening", "transcribing"):
                return
            if OWW_ENABLED and wake_listener and wake_listener.is_initialized():
                wake_listener.trigger_manual_wake(play_acknowledgment=True)
            else:
                bridge.wake_event.set()

        try:
            enable_alt_y = os.environ.get("YUM_DESKTOP_MANAGED") != "1"
            hotkey_listener = HotkeyListener(on_wake=on_hotkey_wake, enable_alt_y=enable_alt_y)
            if hotkey_listener.start():
                print("Global Hotkey Active: Press Win + Alt to wake Yum and speak.")
        except Exception as err:
            print(f"[HOTKEY] Hotkey listener initialization failed: {err}")

    print()
    print("==========================================")
    print("             YUM AI COMPANION")
    print("==========================================")
    if LLM_PROVIDER == "gemini_live" and GEMINI_API_KEY:
        active_llm_label = f"Gemini Live ({GEMINI_LIVE_MODEL})"
        active_voice_label = f"Gemini Live Native ({GEMINI_TTS_VOICE})"
    elif LLM_PROVIDER == "gemini" and GEMINI_API_KEY:
        active_llm_label = f"Gemini ({GEMINI_MODEL})"
        active_voice_label = TTS_PROVIDER
    else:
        active_llm_label = f"Ollama ({OLLAMA_MODEL})"
        active_voice_label = TTS_PROVIDER
    print(f"Model: {active_llm_label}")
    print(f"Voice: {active_voice_label}")
    if LLM_PROVIDER == "gemini_live" and GEMINI_API_KEY:
        speech_label = "Gemini Cloud (0 GB GPU)"
    else:
        speech_label = "Whisper" if MIC_ENABLED else "Disabled (text-only mode)"
    print(f"Speech: {speech_label}")
    print(
        "Tools: Web Search + Browser (Tabs/Overlays/Downloads) + YouTube + "
        "Windows Apps + System Info + Active Window Vision + Timers & Reminders + "
        "Files & Notes + Memory"
    )
    print("==========================================")
    print()
    print("Yum is ready.")

    # Background thread: Warm up Whisper model & generate startup greeting asynchronously
    def _startup_warmup_and_greeting():
        if MIC_ENABLED and not (LLM_PROVIDER == "gemini_live" and not WHISPER_FALLBACK_ENABLED):
            try:
                get_whisper()
            except Exception as e:
                print(f"[WARMUP] Whisper warmup note: {e}")

        ollama_ready = False
        import requests
        if LLM_PROVIDER not in ("gemini", "gemini_live") or not GEMINI_API_KEY:
            start_wait = time.time()
            while time.time() - start_wait < 20:
                try:
                    check_resp = requests.get(
                        "http://127.0.0.1:11434/api/tags",
                        proxies={"http": None, "https": None},
                        timeout=1.5,
                    )
                    if check_resp.status_code == 200:
                        ollama_ready = True
                        break
                except Exception:
                    time.sleep(1.5)

        current_hour = datetime.now().hour
        time_of_day = "morning" if 5 <= current_hour < 12 else "afternoon" if current_hour < 18 else "evening" if current_hour < 22 else "night"

        startup_greeting = None
        if ollama_ready:
            try:
                mem = get_memory_store()
                greeting_parts = [f"Time of day: {time_of_day}"]
                detected_name = USER_NAME
                facts = mem.get_all_facts(min_confidence=0.5)
                for f in facts:
                    if f.key in ("user_name", "my_name", "name"):
                        detected_name = f.value
                        break
                if detected_name:
                    greeting_parts.append(f"User's name: {detected_name}")

                latest_summary = mem.get_latest_summary()
                if latest_summary and latest_summary.summary_text:
                    greeting_parts.append(f"Last session: {latest_summary.summary_text}")

                try:
                    w_resp = requests.get("https://wttr.in/?format=j1", timeout=2.0)
                    if w_resp.status_code == 200:
                        w_data = w_resp.json()
                        current_cond = w_data["current_condition"][0]
                        temp_c = current_cond["temp_C"]
                        desc = current_cond["weatherDesc"][0]["value"]
                        greeting_parts.append(f"Current Weather: {desc}, {temp_c}°C")
                except Exception:
                    pass

                try:
                    from tools.todo_tools import get_pending_todos_summary
                    todo_summary = get_pending_todos_summary()
                    if todo_summary:
                        greeting_parts.append(f"User's pending to-do list: {todo_summary}")
                except Exception:
                    pass

                try:
                    from tools.coach_tools import get_coach_context_snapshot
                    coach_snapshot = get_coach_context_snapshot()
                    if coach_snapshot:
                        greeting_parts.append(f"Coach status: {coach_snapshot}")
                except Exception:
                    pass

                context = sanitize_untrusted_text("\n".join(greeting_parts), max_len=1500)
                name_ref = detected_name or "the user"

                resp = requests.post(
                    OLLAMA_URL,
                    json={
                        "model": OLLAMA_FAST_MODEL,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    f"You are Yum, a witty, warm best friend living on {name_ref}'s PC. Generate a single punchy, natural greeting "
                                    f"(1-2 sentences max) for {name_ref} who just started you up. "
                                    "Use their name naturally if provided. Reference the time of day or what they were doing with light banter. "
                                    "If they have pending tasks on their to-do list, playfully nudge them about getting started. "
                                    "Sound relaxed and human, never robotic. No emojis. No markdown. Plain spoken text only."
                                ),
                            },
                            {"role": "user", "content": f"Generate a startup greeting based on this context:\n{context}"},
                        ],
                        "stream": False,
                        "think": False,
                        "keep_alive": OLLAMA_KEEP_ALIVE,
                        "options": {"num_ctx": 2048},
                    },
                    proxies={"http": None, "https": None},
                    timeout=25,
                )
                if resp.status_code == 200:
                    import re as _re
                    content = resp.json().get("message", {}).get("content", "").strip()
                    content = _re.sub(r'<think>.*?</think>', '', content, flags=_re.DOTALL).strip()
                    if content and 5 < len(content) < 200:
                        startup_greeting = content
            except Exception as e:
                print(f"[GREETING] Personalized greeting failed ({e}), using default.")

        if not startup_greeting:
            todo_brief = ""
            try:
                from tools.todo_tools import get_pending_todos_summary
                ts = get_pending_todos_summary()
                if ts:
                    todo_brief = f" You have {ts}."
            except Exception:
                pass

            try:
                from tools.coach_tools import get_coach_context_snapshot
                coach_snapshot = get_coach_context_snapshot()
                if coach_snapshot:
                    todo_brief = f"{todo_brief} {coach_snapshot.strip()}"
            except Exception:
                pass

            if time_of_day == "night":
                startup_greeting = f"Hey! Yum is online and listening.{todo_brief}"
            else:
                startup_greeting = f"Good {time_of_day}! Yum is online.{todo_brief}"

        print(f"\n[GREETING] {startup_greeting}")
        if LLM_PROVIDER == "gemini_live" and GEMINI_API_KEY:
            try:
                bridge.emit_card("Yum Online", startup_greeting, card_type="info")
                speak_acknowledgment()
            except Exception:
                pass
        elif bridge.current_state == "idle" and not is_speaking():
            speak(startup_greeting)

    warmup_worker = threading.Thread(target=_startup_warmup_and_greeting, daemon=True, name="YumWarmupWorker")
    warmup_worker.start()

    from audio.recorder import has_usable_input_device
    hardware_mic = has_usable_input_device()
    mic_available = (MIC_ENABLED or live_session is not None) and hardware_mic

    if live_session is not None and hardware_mic:
        print("Live Voice Mode Ready: Press Win+Alt to start/stop a live Gemini 4 voice call.")
        bridge.emit_state("idle", {"mic_status": "connected"})
    elif mic_available and OWW_ENABLED and wake_listener and wake_listener.is_initialized():
        print(f"Voice Mode Active: Say \"{wake_listener.wake_name}\" or press Win+Alt to activate. Press Ctrl+C to quit.")
    elif mic_available:
        print("Voice Mode Ready (Push-to-Talk): Press Win+Alt, Alt+Y, or click Dynamic Island mic.")
    else:
        if not MIC_ENABLED:
            print("[AUDIO] MIC_ENABLED=false — running in lightweight Text-Only Mode.")
        elif INPUT_DEVICE_NAME_HINT:
            print(f"[AUDIO] No active microphone matching '{INPUT_DEVICE_NAME_HINT}' detected.")
            print("[AUDIO TIP] If using a wireless headset or earbuds, ensure Bluetooth is connected and the microphone is active.")
        else:
            print("[AUDIO] No usable microphone detected.")
        print("[AUDIO] Press Ctrl+Shift+Space (or Ctrl+K) in Dynamic Island to chat.")
        bridge.emit_state("idle", {"mic_status": "disconnected", "hint": INPUT_DEVICE_NAME_HINT})

    shutdown_sentinel = PROJECT_ROOT / "data" / ".shutdown"
    if shutdown_sentinel.exists():
        try:
            shutdown_sentinel.unlink()
        except OSError:
            pass

    followup_mode = False

    try:
        while True:
            try:
                if bridge.shutdown_event.is_set() or shutdown_sentinel.exists():
                    print("\n[SHUTDOWN] Graceful shutdown signal received.")
                    break

                # Check pending UI confirmation (Allow / Deny buttons)
                if bridge.pending_confirmation_event.is_set():
                    bridge.pending_confirmation_event.clear()
                    approved = bool(bridge.confirmation_result)
                    bridge.confirmation_result = None
                    conf_res = resolve_ui_confirmation(approved)
                    if conf_res:
                        with history_lock:
                            history.append({"role": "assistant", "content": conf_res})
                        if live_session is not None:
                            bridge.emit_assistant_response(conf_res)
                            bridge.emit_state("idle")
                        else:
                            speak(conf_res)
                    else:
                        bridge.emit_state("idle")
                    continue

                # =================================================
                # WAKE WORD / RECORD / DESKTOP INPUT
                # =================================================
                typed_text = bridge.get_queued_text_input()
                if typed_text:
                    if live_session is not None:
                        bridge.check_wake_triggered()
                        bridge.cancel_event.clear()
                        memory_context = (
                            memory.build_context(session_id, max_facts=MAX_CONTEXT_FACTS, query=typed_text)
                            if (memory_enabled and memory and session_id) else None
                        )
                        direct_resp = route_direct_command(typed_text, bridge, history, memory_context, chat_with_llm)
                        if direct_resp is not None:
                            bridge.emit_transcription(typed_text, source="text")
                            with history_lock:
                                if not (history and history[-1].get("role") == "assistant" and history[-1].get("content") == direct_resp):
                                    history.append({"role": "assistant", "content": direct_resp})
                            bridge.emit_assistant_response(direct_resp)
                            bridge.emit_state("idle")
                            continue
                        bridge.emit_transcription(typed_text, source="text")
                        bridge.emit_state("thinking")
                        live_session.send_text(typed_text)
                        continue
                    if is_speaking():
                        stop_speaking()
                    bridge.cancel_event.clear()
                    bridge.check_wake_triggered()
                    if wake_listener:
                        wake_listener.clear_wake()
                    user_text = typed_text
                    input_source = "text"
                    followup_mode = False
                    bridge.emit_transcription(user_text, source="text")
                    bridge.emit_state("thinking")
                elif live_session is not None:
                    if bridge.check_wake_triggered():
                        started = live_session.toggle_call()
                        if started:
                            print("[LIVE CALL] Started — speak anytime (press Win+Alt again to hang up).")
                        else:
                            print("[LIVE CALL] Hung up.")
                        bridge.emit_card(
                            "Live Voice Call",
                            "Listening live — press Win+Alt to hang up." if started else "Live call ended.",
                            card_type="info",
                        )
                        continue
                    time.sleep(0.08)
                    continue
                elif followup_mode:
                    # Continuous conversation follow-up window (no wake word needed)
                    print("\n[Continuous Chat] Listening for follow-up (5.5s window)...")
                    time.sleep(0.35)
                    bridge.cancel_event.clear()
                    bridge.emit_state("listening", {"mode": "followup"})
                    if OWW_ENABLED and wake_listener and wake_listener.is_initialized():
                        wake_listener.pause_for_recording()
                        device_idx, samplerate = wake_listener.get_recording_parameters()
                        try:
                            audio_path = record_audio(
                                device_idx=device_idx,
                                samplerate=samplerate,
                                on_level=bridge.emit_audio_level,
                                cancel_event=bridge.cancel_event,
                            )
                        finally:
                            wake_listener.request_resume()
                    else:
                        audio_path = record_audio(
                            on_level=bridge.emit_audio_level,
                            cancel_event=bridge.cancel_event,
                        )

                    bridge.check_wake_triggered()
                    if wake_listener:
                        wake_listener.clear_wake()

                    if not audio_path:
                        print(f"[Follow-up window closed. Listening for '{wake_listener.wake_name if wake_listener else 'wake word'}']")
                        followup_mode = False
                        bridge.emit_state("idle")
                        continue

                    print()
                    print("Transcribing...")
                    bridge.emit_state("transcribing")
                    user_text = transcribe(audio_path)

                    if not user_text:
                        followup_mode = False
                        bridge.emit_state("idle")
                        continue

                    dismiss_words = {"thanks", "thank you", "that's all", "thats all", "go to sleep", "nevermind", "never mind", "bye", "goodbye"}
                    if user_text.lower().strip(" .!?,") in dismiss_words:
                        print(f"You: {user_text}")
                        speak("Anytime.")
                        followup_mode = False
                        continue

                    input_source = "voice"
                    bridge.emit_transcription(user_text, source="voice")
                else:
                    if bridge.current_state != "idle":
                        bridge.emit_state("idle")
                    wake_detected = False

                    if OWW_ENABLED and wake_listener and wake_listener.is_initialized():
                        # Non-blocking poll for wake word
                        wake_detected = wake_listener.wait_for_wake(timeout=0.15)
                        if not wake_detected and bridge.check_wake_triggered():
                            wake_listener.trigger_manual_wake(play_acknowledgment=True)
                            wake_detected = True
                        if not wake_detected:
                            continue
                    elif bridge.check_wake_triggered():
                        wake_detected = True
                        try:
                            speak_acknowledgment()
                        except Exception:
                            pass
                    else:
                        # Idle loop waiting for desktop text or UI wake
                        time.sleep(0.08)
                        continue

                    # Consume any lingering manual wake trigger & stale cancel flag
                    bridge.check_wake_triggered()
                    bridge.cancel_event.clear()

                    # Instant Barge-In: Halt any ongoing speech immediately
                    if is_speaking():
                        stop_speaking()

                    bridge.emit_state("listening")
                    if OWW_ENABLED and wake_listener and wake_listener.is_initialized():
                        device_idx, samplerate = wake_listener.get_recording_parameters()
                        try:
                            audio_path = record_audio(
                                device_idx=device_idx,
                                samplerate=samplerate,
                                on_level=bridge.emit_audio_level,
                                cancel_event=bridge.cancel_event,
                            )
                        finally:
                            wake_listener.request_resume()
                    else:
                        audio_path = record_audio(
                            on_level=bridge.emit_audio_level,
                            cancel_event=bridge.cancel_event,
                        )

                    bridge.check_wake_triggered()
                    if wake_listener:
                        wake_listener.clear_wake()

                    if not audio_path:
                        bridge.emit_state("idle")
                        continue

                    # =================================================
                    # TRANSCRIBE
                    # =================================================
                    print()
                    print("Transcribing...")
                    bridge.emit_state("transcribing")
                    user_text = transcribe(audio_path)

                    if not user_text:
                        print("I couldn't understand that.")
                        bridge.emit_state("idle")
                        continue

                    input_source = "voice"
                    bridge.emit_transcription(user_text, source="voice")

                print()
                print(f"You: {user_text}")

                # =================================================
                # BUILD CONTEXT FROM MEMORY
                # =================================================
                memory_context = None
                if memory_enabled and memory and session_id:
                    memory_context = memory.build_context(
                        session_id,
                        max_facts=MAX_CONTEXT_FACTS,
                        query=user_text,
                    )

                # =================================================
                # ADD USER MESSAGE
                # =================================================
                with history_lock:
                    history.append(
                        {
                            "role": "user",
                            "content": user_text,
                        }
                    )

                # =================================================
                # DIRECT COMMAND ROUTING
                # =================================================
                response = route_direct_command(user_text, bridge, history, memory_context, chat_with_llm)
                spoken_via_stream = False

                if response is not None:
                    # History was already updated for web_search via chat_with_llm, avoid duplicating
                    with history_lock:
                        if not (history and history[-1].get("role") == "assistant" and history[-1].get("content") == response):
                            history.append({"role": "assistant", "content": response})
                else:
                    # =================================================
                    # CHAT (Streaming LLM + Sentence-by-Sentence TTS)
                    # =================================================
                    # For cloud Gemini TTS, synthesize the full reply in ONE API call
                    # to avoid burning quota per sentence or switching voices mid-reply.
                    use_single_tts = (TTS_PROVIDER == "gemini")
                    bridge.emit_state("thinking")
                    if use_single_tts:
                        speech_player = None
                        spoken_via_stream = False
                        on_sentence = None
                    else:
                        speech_player = StreamingSpeechPlayer()
                        speech_player.start()
                        spoken_via_stream = True

                        def on_sentence(sentence: str):
                            speech_player.enqueue_sentence(sentence)

                    # Determine forced model from Dynamic Island toggle
                    active_mode = bridge.get_model_mode()
                    forced_llm = None
                    if LLM_PROVIDER not in ("gemini", "gemini_live") or not GEMINI_API_KEY:
                        if active_mode == "fast":
                            forced_llm = OLLAMA_FAST_MODEL
                        elif active_mode == "brain":
                            forced_llm = OLLAMA_BRAIN_MODEL

                    try:
                        response = chat_with_llm(
                            history,
                            memory_context=memory_context,
                            on_sentence=on_sentence,
                            force_model=forced_llm,
                            abort_check=lambda: (bool(speech_player) and getattr(speech_player, "cancelled", False)) or bridge.cancel_event.is_set() or bridge.shutdown_event.is_set(),
                            enable_thinking=(active_mode == "brain"),
                            tool_mode=("brain" if active_mode == "brain" else "fast"),
                        )
                    finally:
                        if speech_player:
                            speech_player.finish()
                            was_aborted = getattr(speech_player, "cancelled", False) or bridge.cancel_event.is_set()
                            if response and not was_aborted:
                                bridge.emit_assistant_response(response)
                            bridge.emit_state("idle")

                # =================================================
                # SPEAK (For direct commands or non-streamed paths)
                # =================================================
                if response and not spoken_via_stream:
                    speak(response)
                    try:
                        from tools.system_tools import PENDING_CLOSE
                        from tools.browser_tools import PENDING_BROWSER_ACTION
                        if PENDING_CLOSE:
                            bridge.emit_confirmation_request(f"Close {PENDING_CLOSE['application']}?")
                        elif PENDING_BROWSER_ACTION:
                            bridge.emit_confirmation_request(f"{PENDING_BROWSER_ACTION['action']} on {PENDING_BROWSER_ACTION['target']}?")
                    except Exception:
                        pass

                # =================================================
                # ASYNC SAVE CONVERSATION TO MEMORY
                # =================================================
                if memory_enabled and memory and session_id and response:
                    memory.save_conversation(session_id, user_text, response)
                    turn_count += 1

                    # Periodic asynchronous memory extraction (non-blocking)
                    if turn_count % SUMMARY_INTERVAL == 0:
                        def _extract_facts_bg(mem_store, s_id, interval):
                            try:
                                recent = mem_store.get_recent_conversations(s_id, limit=interval)
                                conv_text = "\n".join([
                                    f"User: {c.user_text}\nYum: {c.assistant_text}"
                                    for c in recent
                                ])
                                extracted = mem_store.extract_facts_from_text(conv_text)
                                for fact in extracted:
                                    mem_store.save_fact(
                                        fact["key"],
                                        fact["value"],
                                        confidence=fact.get("confidence", 0.6),
                                        source=fact.get("source", "extraction")
                                    )
                                print(f"[Memory] Background extracted {len(extracted)} facts.")
                            except Exception as e:
                                print(f"[Memory] Async extraction warning: {e}")

                        threading.Thread(
                            target=_extract_facts_bg,
                            args=(memory, session_id, SUMMARY_INTERVAL),
                            daemon=True,
                        ).start()

                # Enforce sliding history window and context limits
                with history_lock:
                    history[:] = prune_history(
                        history,
                        max_messages=MAX_HISTORY_MESSAGES,
                        max_tool_chars=MAX_TOOL_RESULT_CHARS,
                    )

                # Enable continuous follow-up window for fluid voice conversation
                followup_mode = bool(mic_available and response and input_source == "voice")

            except KeyboardInterrupt:
                print()
                print("Yum: Alright, I'm out.")
                break

            except Exception as error:
                with history_lock:
                    history[:] = prune_history(
                        history,
                        max_messages=MAX_HISTORY_MESSAGES,
                        max_tool_chars=MAX_TOOL_RESULT_CHARS,
                    )
                engine_logger.exception("Unhandled error in main loop: %s", error)
                print(f"\nYum error: {error}")
                err_str = str(error)
                if "Ollama" in err_str or "11434" in err_str or "ConnectionRefused" in err_str or "Failed to establish a new connection" in err_str:
                    card_content = (
                        "**Ollama Offline**\n\n"
                        "Cannot connect to Ollama at `http://localhost:11434`.\n\n"
                        "Please verify:\n"
                        "1. Ollama is running (`ollama serve`)\n"
                        "2. Configured model is installed (`ollama pull qwen3.5:9b`)"
                    )
                    speak_text = "I couldn't reach Ollama. Please make sure Ollama is running."
                else:
                    card_content = f"**System Alert**\n\n{err_str}"
                    speak_text = "I ran into an issue processing that request."

                try:
                    bridge.emit_card(title="System Alert", content=card_content, card_type="error")
                    bridge.emit_state("idle")
                    speak(speak_text)
                except Exception:
                    pass
                time.sleep(1)

    finally:
        # Graceful shutdown
        if live_session is not None:
            try:
                live_session.stop_call()
            except Exception:
                pass
        if hotkey_listener:
            hotkey_listener.stop()
        if wake_listener:
            wake_listener.stop()
        if memory_enabled and memory and session_id:
            try:
                recent = memory.get_recent_conversations(session_id, limit=20)
                if recent:
                    from memory import generate_summary_via_llm
                    # Build a text block of the recent conversations
                    conv_block = "\n\n".join([f"User: {c.user_text}\nYum: {c.assistant_text}" for c in recent])
                    summary = generate_summary_via_llm(conv_block)
                    if not summary:
                        summary = f"Session with {len(recent)} exchanges."
                    memory.end_session(session_id, summary)
                else:
                    memory.end_session(session_id, "Session closed without conversation.")
            except Exception as e:
                print(f"Session summary error: {e}")
            shutdown_memory()
        if shutdown_sentinel.exists():
            try:
                shutdown_sentinel.unlink()
            except OSError:
                pass
        print("Shutting down browser...")
        shutdown_result = shutdown_browser()
        print(shutdown_result)
        if bridge:
            bridge.stop()


if __name__ == "__main__":
    main()