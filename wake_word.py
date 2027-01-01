"""
Wake Word Listener for Yum.
Uses OpenWakeWord to detect the "Hey Yum" / "Yum" wake word.
Manages microphone lifecycle to avoid conflicts with the recorder.

CRITICAL: The wake listener MUST release the microphone BEFORE playing the
acknowledgment TTS. This prevents the assistant's own voice from triggering
the wake word (feedback loop). The microphone is re-acquired only after the
main thread signals that recording is complete.
"""

import queue
import threading
import time
import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly
from openwakeword import Model
from typing import Optional, Callable
from pathlib import Path

from config import (
    OWW_ENABLED,
    OWW_THRESHOLD,
    OWW_INPUT_GAIN,
    OWW_MODEL_PATH,
    OWW_INFERENCE_FRAMEWORK,
    OWW_SAMPLE_RATE,
    OWW_FRAME_SIZE,
    WAKE_WORD_ACKNOWLEDGMENT,
    INPUT_DEVICE_NAME_HINT,
    EXCLUDED_INPUT_DEVICE_HINTS,
)

_active_wake_listener: Optional["WakeWordListener"] = None


def get_active_wake_listener() -> Optional["WakeWordListener"]:
    return _active_wake_listener


class WakeWordListener:
    """
    Background thread that listens for the "Hey Yum" / "Yum" wake word using OpenWakeWord.
    Manages microphone lifecycle to avoid conflicts with the recorder.

    CRITICAL: The wake listener MUST release the microphone BEFORE playing the
    acknowledgment TTS. This prevents the assistant's own voice from triggering
    the wake word (feedback loop). The microphone is re-acquired only after the
    main thread signals that recording is complete.
    """

    def __init__(
        self,
        on_wake: Callable[[], None],
        on_error: Callable[[Exception], None],
        speak_acknowledgment: Callable[[str], None],
    ):
        self._on_wake = on_wake
        self._on_error = on_error
        self._speak_acknowledgment = speak_acknowledgment

        self._model: Optional[Model] = None
        self._stream: Optional[sd.InputStream] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._wake_notification_event = threading.Event()
        self._ready_event = threading.Event()  # Signals mic is acquired and listening
        self._mic_lock = threading.RLock()
        self._buffer_lock = threading.Lock()
        self._mic_owned = False
        self._initialized = False
        self._resume_requested = False
        self._paused_for_recording = False
        self._audio_queue: queue.Queue = queue.Queue(maxsize=50)
        self._buffer = np.array([], dtype=np.float32)
        self._device_idx = None
        self._device_samplerate = 16000
        self._audio_peak = 0.0
        self._audio_started_at = None
        self._silent_warning_shown = False
        self._reported_silent = False
        self._score_key = Path(OWW_MODEL_PATH).stem if OWW_MODEL_PATH else "yum"
        self._best_score = 0.0
        self._window_best_score = 0.0
        self._window_peak = 0.0
        self._last_score_log = 0.0

    def initialize(self) -> bool:
        """Initialize OpenWakeWord model and prepare for listening."""
        if self._initialized:
            return True

        if not OWW_ENABLED:
            return False

        try:
            if OWW_MODEL_PATH and Path(OWW_MODEL_PATH).exists():
                print(f"Loading custom OpenWakeWord model ({Path(OWW_MODEL_PATH).name})...")
                self._model = Model(
                    wakeword_models=[str(OWW_MODEL_PATH)],
                    inference_framework=OWW_INFERENCE_FRAMEWORK,
                )
                self._score_key = Path(OWW_MODEL_PATH).stem
            else:
                # Use built-in "hey_jarvis" model (downloads ~10MB on first run)
                print("Loading OpenWakeWord model (downloads ~10MB on first run)...")
                self._model = Model(
                    wakeword_models=["hey_jarvis"],
                    inference_framework=OWW_INFERENCE_FRAMEWORK,
                )
                self._score_key = "hey_jarvis"

            self._initialized = True
            return True
        except Exception as e:
            self._on_error(e)
            return False

    @property
    def wake_name(self) -> str:
        """Display name of the active wake word."""
        if "yum" in self._score_key.lower():
            return "Hey Yum"
        return "Hey Jarvis"

    def _find_input_device(self) -> Optional[int]:
        """Find a usable microphone matching configured hint or fallback."""
        try:
            from audio.recorder import find_input_device
            idx, _ = find_input_device()
            return idx
        except Exception:
            return None

    def _acquire_mic(self) -> bool:
        """Acquire microphone ownership for wake word listening."""
        with self._mic_lock:
            if self._mic_owned:
                return True

            device_idx = self._find_input_device()
            if device_idx is None:
                return False

            try:
                device_info = sd.query_devices(device_idx)
                self._device_idx = device_idx

                # Prefer native 16000 Hz to avoid resample_poly chunk boundary artifacts
                stream_samplerate = OWW_SAMPLE_RATE
                try:
                    sd.check_input_settings(
                        device=device_idx,
                        samplerate=OWW_SAMPLE_RATE,
                        channels=1,
                        dtype="float32",
                    )
                except Exception:
                    stream_samplerate = int(device_info["default_samplerate"])

                self._device_samplerate = stream_samplerate

                # Drain any stale audio from a previous session
                with self._buffer_lock:
                    while not self._audio_queue.empty():
                        try:
                            self._audio_queue.get_nowait()
                        except queue.Empty:
                            break
                    self._buffer = np.array([], dtype=np.float32)

                def callback(indata, frames, time_info, status):
                    # Keep this callback light — never run model.predict here
                    # or PortAudio drops frames and wake detection fails.
                    if self._stop_event.is_set():
                        return

                    indata_peak = float(np.max(np.abs(indata)))
                    self._audio_peak = max(self._audio_peak, indata_peak)
                    self._window_peak = max(self._window_peak, indata_peak)

                    samples = indata[:, 0].astype(np.float32, copy=False)
                    if self._device_samplerate != OWW_SAMPLE_RATE:
                        samples = resample_poly(
                            samples, OWW_SAMPLE_RATE, self._device_samplerate
                        ).astype(np.float32)

                    try:
                        self._audio_queue.put_nowait(samples)
                    except queue.Full:
                        pass  # Drop oldest-path overload rather than block callback

                self._stream = sd.InputStream(
                    device=device_idx,
                    samplerate=self._device_samplerate,
                    channels=1,
                    dtype="float32",
                    callback=callback,
                    blocksize=int(self._device_samplerate * 0.08),  # ~80ms
                )
                self._stream.start()
                self._mic_owned = True
                self._audio_peak = 0.0
                self._window_peak = 0.0
                self._best_score = 0.0
                self._window_best_score = 0.0
                self._audio_started_at = time.monotonic()
                self._silent_warning_shown = False
                self._reported_silent = False
                self._last_score_log = time.monotonic()
                print(
                    f'Wake microphone: [{device_idx}] {device_info["name"]} '
                    f'({self._device_samplerate} Hz) '
                    f'threshold={OWW_THRESHOLD} gain={OWW_INPUT_GAIN}'
                )
                self._ready_event.set()
                return True

            except Exception as e:
                self._on_error(e)
                return False

    def _release_mic(self) -> None:
        """Release microphone ownership."""
        with self._mic_lock:
            if self._stream:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
            self._mic_owned = False
            with self._buffer_lock:
                self._buffer = np.array([], dtype=np.float32)
                while not self._audio_queue.empty():
                    try:
                        self._audio_queue.get_nowait()
                    except queue.Empty:
                        break
                if self._model:
                    try:
                        self._model.reset()
                    except Exception:
                        pass
            self._ready_event.clear()

    def _process_audio(self) -> bool:
        """Pull queued audio, run wake-word inference. Returns True if detected."""
        with self._buffer_lock:
            if not self._mic_owned or self._model is None:
                return False

            while True:
                try:
                    chunk = self._audio_queue.get_nowait()
                except queue.Empty:
                    break
                self._buffer = (
                    np.concatenate([self._buffer, chunk]) if self._buffer.size else chunk
                )

            detected = False
            while len(self._buffer) >= OWW_FRAME_SIZE:
                frame = self._buffer[:OWW_FRAME_SIZE]
                self._buffer = self._buffer[OWW_FRAME_SIZE:]
                frame_peak = float(np.max(np.abs(frame)))
                if frame_peak > 0:
                    # Direct digital gain boost with soft clipping so quiet mics trigger at normal volume
                    boosted = np.clip(frame * OWW_INPUT_GAIN, -0.95, 0.95)
                else:
                    boosted = frame
                pcm = (boosted * 32767.0).astype(np.int16)
                scores = self._model.predict(pcm)
                score = float(scores.get(self._score_key, 0.0))
                if score > self._best_score:
                    self._best_score = score
                if score > self._window_best_score:
                    self._window_best_score = score
                if score >= OWW_THRESHOLD:
                    detected = True
                    break

            return detected

    def start(self) -> bool:
        """Start the wake word listener thread."""
        if not self.initialize():
            return False

        self._stop_event.clear()
        self._wake_event.clear()
        self._wake_notification_event.clear()
        self._ready_event.clear()
        self._resume_requested = False

        mic_acquired = self._acquire_mic()
        if not mic_acquired:
            print(
                f"[AUDIO] No active microphone matching '{INPUT_DEVICE_NAME_HINT}' detected yet. "
                "Wake listener in standby (will auto-activate when connected)."
            )

        self._thread = threading.Thread(target=self._run, daemon=True, name="WakeWordThread")
        self._thread.start()

        if mic_acquired:
            self._ready_event.wait(timeout=5.0)

        global _active_wake_listener
        _active_wake_listener = self
        return True

    def _run(self) -> None:
        """Main loop — process mic audio and wait for wake word detection."""
        if self._mic_owned:
            print(f'Listening for "{self.wake_name}"...')
            self._ready_event.set()

        while not self._stop_event.is_set():
            if self._paused_for_recording:
                if self._stop_event.wait(timeout=0.05):
                    break
                continue

            if not self._mic_owned:
                if self._acquire_mic():
                    self._resume_requested = False
                    self._ready_event.set()
                    print(f'[AUDIO] Microphone acquired: [{self._device_idx}]. Listening for "{self.wake_name}"...')
                    try:
                        from server.bridge import get_bridge
                        get_bridge().emit_state("idle", {"mic_status": "connected"})
                    except Exception:
                        pass
                else:
                    self._resume_requested = False
                    if self._stop_event.wait(timeout=2.0):
                        break
                    continue

            if (
                not self._silent_warning_shown
                and self._audio_started_at is not None
                and time.monotonic() - self._audio_started_at >= 3
                and self._audio_peak < 0.01
            ):
                print(
                    "Wake microphone input is nearly silent. Check Windows "
                    "microphone permissions, input mute, and INPUT_DEVICE_NAME_HINT."
                )
                print(
                    "Tip: run  python scripts/debug_wake.py  to see live scores and which mic is used."
                )
                self._silent_warning_shown = True
                self._reported_silent = True
                try:
                    from server.bridge import get_bridge
                    get_bridge().emit_state("idle", {"mic_status": "silent"})
                except Exception:
                    pass
            elif self._reported_silent and self._audio_peak >= 0.015:
                self._reported_silent = False
                try:
                    from server.bridge import get_bridge
                    get_bridge().emit_state("idle", {"mic_status": "connected"})
                except Exception:
                    pass

            # Periodic score feedback showing current recent activity
            now = time.monotonic()
            if now - self._last_score_log >= 3.0:
                if self._window_best_score >= 0.05:
                    print(
                        f"Wake score: {self._window_best_score:.3f} "
                        f"(need >= {OWW_THRESHOLD}) peak={self._window_peak:.3f}"
                    )
                self._window_best_score = 0.0
                self._window_peak = 0.0
                self._last_score_log = now

            if self._mic_owned and self._process_audio():
                # Internal only — do NOT notify main until mic is released.
                self._wake_event.set()

            if self._wake_event.wait(timeout=0.05):
                if self._stop_event.is_set():
                    break

                print(f"{self.wake_name} detected (score>={OWW_THRESHOLD})")
                self._wake_event.clear()

                # CRITICAL: Release mic BEFORE ack TTS and BEFORE notifying main.
                # Otherwise record_audio() opens a second stream on the same device.
                self._paused_for_recording = True
                self._release_mic()
                self._resume_requested = False

                try:
                    self._speak_acknowledgment(WAKE_WORD_ACKNOWLEDGMENT)
                except Exception:
                    pass

                # Hand off to main only after the wake mic is fully released.
                self._wake_notification_event.set()
                self._on_wake()

                while not self._stop_event.is_set() and not self._resume_requested:
                    if self._stop_event.wait(timeout=0.05):
                        break

                if self._stop_event.is_set():
                    break

                self._paused_for_recording = False
                self._resume_requested = False
                if self._acquire_mic():
                    if self._ready_event.wait(timeout=5.0):
                        print(f'Listening for "{self.wake_name}"...')
                    else:
                        self._on_error(RuntimeError("Microphone re-acquisition timed out"))
                else:
                    time.sleep(1.0)

    def pause_for_recording(self) -> bool:
        """Pause wake word listening and release the microphone so record_audio() can run."""
        self._paused_for_recording = True
        self._resume_requested = False
        with self._mic_lock:
            self._release_mic()
            return True

    def trigger_manual_wake(self, play_acknowledgment: bool = True) -> bool:
        """Manually trigger wake from external UI or shortcut.
        Releases the microphone immediately and signals ready for recording."""
        if self._paused_for_recording or self._wake_notification_event.is_set():
            return False
        self.pause_for_recording()
        if play_acknowledgment and self._speak_acknowledgment:
            try:
                self._speak_acknowledgment(WAKE_WORD_ACKNOWLEDGMENT)
            except Exception:
                pass
        self._wake_notification_event.set()
        return True

    def clear_wake(self) -> None:
        """Discard any pending wake notifications to prevent stacked listening cycles."""
        self._wake_event.clear()
        self._wake_notification_event.clear()

    def request_resume(self) -> None:
        """Call only after record_audio() returns. Re-acquires the wake microphone."""
        self._wake_notification_event.clear()
        self._paused_for_recording = False
        self._resume_requested = True
        if self._device_idx is not None:
            self._ready_event.wait(timeout=2.0)

    def switch_microphone(self) -> None:
        """Release current wake mic so the run loop immediately acquires the newly selected device."""
        if not self._paused_for_recording:
            self._release_mic()

    def get_recording_parameters(self) -> tuple[Optional[int], Optional[int]]:
        """Return the microphone selected for the current wake session."""
        if self._device_idx is None or self._device_samplerate is None:
            try:
                from audio.recorder import find_input_device
                idx, dev = find_input_device()
                if idx is not None and dev:
                    return idx, int(dev.get("default_samplerate", 16000))
            except Exception:
                pass
            return None, None
        return self._device_idx, self._device_samplerate

    def wait_for_wake(self, timeout: Optional[float] = None) -> bool:
        """Wait for wake word detection. Returns True if detected."""
        return self._wake_notification_event.wait(timeout=timeout)

    def stop(self) -> None:
        """Stop the listener and release resources."""
        self._stop_event.set()
        self._paused_for_recording = False
        self._wake_event.set()
        self._wake_notification_event.set()
        self._ready_event.set()

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

        self._release_mic()

        with self._buffer_lock:
            if self._model:
                self._model = None

        global _active_wake_listener
        if _active_wake_listener is self:
            _active_wake_listener = None

        self._initialized = False

    def is_initialized(self) -> bool:
        return self._initialized

    def is_listening(self) -> bool:
        return self._mic_owned and not self._stop_event.is_set()
