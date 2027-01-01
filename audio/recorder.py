"""
Microphone input and Voice Activity Detection (VAD) recording for Yum.
"""

import queue
import sys
import tempfile
import threading
import time
from collections import deque
from typing import Optional, Tuple, Dict, Any, Callable, List
import numpy as np
import sounddevice as sd
import soundfile as sf

from config import (
    INPUT_DEVICE_NAME_HINT,
    EXCLUDED_INPUT_DEVICE_HINTS,
    VAD_SILENCE_DURATION,
    VAD_INITIAL_TIMEOUT,
    VAD_MAX_DURATION,
    VAD_MIN_THRESHOLD,
    AUDIO_INPUT_GAIN,
)


def _can_open_input_stream(idx: int, dev: Dict[str, Any]) -> bool:
    """Test if an audio input device can actually be opened and started."""
    try:
        sr = int(dev.get("default_samplerate", 16000))
        # Important: pass callback to support Windows WDM-KS / WASAPI devices without blocking API error
        stream = sd.InputStream(
            device=idx,
            samplerate=sr,
            channels=1,
            dtype="float32",
            blocksize=512,
            callback=lambda *args: None,
        )
        stream.start()
        stream.stop()
        stream.close()
        return True
    except Exception:
        return False


_custom_input_device_idx: Optional[int] = None


def get_available_microphones() -> List[Dict[str, Any]]:
    """Return list of available audio input devices for UI settings."""
    try:
        devices = sd.query_devices()
        results = []
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                results.append({
                    "index": idx,
                    "name": dev.get("name", f"Microphone {idx}"),
                    "channels": dev.get("max_input_channels", 1),
                    "default_samplerate": int(dev.get("default_samplerate", 16000)),
                })
        return results
    except Exception:
        return []


def set_custom_microphone_device(idx: Optional[int]) -> bool:
    """Manually select an active microphone device index."""
    global _custom_input_device_idx
    _custom_input_device_idx = idx
    return True


def find_input_device(allow_excluded: bool = False, refresh_driver: bool = False) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
    """Find a usable microphone, prioritizing manual selection, configured hint, then working devices.
    Returns (None, None) safely if no microphone is currently connected/usable."""
    try:
        devices = sd.query_devices()
    except Exception:
        devices = []

    def _search(dev_list):
        if not dev_list:
            return None, None

        # Priority 0: Explicitly chosen custom device index
        if _custom_input_device_idx is not None and 0 <= _custom_input_device_idx < len(dev_list):
            dev = dev_list[_custom_input_device_idx]
            if dev.get("max_input_channels", 0) > 0 and _can_open_input_stream(_custom_input_device_idx, dev):
                return _custom_input_device_idx, dev

        excluded = [e.lower().strip() for e in EXCLUDED_INPUT_DEVICE_HINTS if e.strip()]
        hint = INPUT_DEVICE_NAME_HINT.lower().strip() if INPUT_DEVICE_NAME_HINT else ""

        # Priority 1: Match configured hint first
        if hint:
            for idx, dev in enumerate(dev_list):
                if dev.get("max_input_channels", 0) > 0 and hint in dev.get("name", "").lower():
                    if _can_open_input_stream(idx, dev):
                        return idx, dev

        # Priority 2: Real hardware input devices first, generic Windows mappers second
        mapper_hints = ("microsoft sound mapper", "primary sound capture driver")
        real_candidates = []
        mapper_candidates = []
        for idx, dev in enumerate(dev_list):
            name_lower = dev.get("name", "").lower()
            if dev.get("max_input_channels", 0) > 0 and not any(e in name_lower for e in excluded):
                if any(m in name_lower for m in mapper_hints):
                    mapper_candidates.append((idx, dev))
                else:
                    real_candidates.append((idx, dev))

        for idx, dev in real_candidates + mapper_candidates:
            if _can_open_input_stream(idx, dev):
                return idx, dev

        # Priority 3: Try default input device (if not excluded)
        try:
            default_idx = sd.default.device[0]
            if default_idx is not None and default_idx >= 0 and default_idx < len(dev_list):
                dev = dev_list[default_idx]
                if dev.get("max_input_channels", 0) > 0 and not any(e in dev.get("name", "").lower() for e in excluded):
                    if _can_open_input_stream(default_idx, dev):
                        return default_idx, dev
        except Exception:
            pass

        # Priority 4: Fallback to excluded devices ONLY if allow_excluded is explicitly True
        if allow_excluded:
            for idx, dev in enumerate(dev_list):
                if dev.get("max_input_channels", 0) > 0 and _can_open_input_stream(idx, dev):
                    return idx, dev

        return None, None

    found_idx, found_dev = _search(devices)
    if found_idx is not None:
        return found_idx, found_dev

    # Never call sd._terminate()/_initialize() mid-process: PortAudio teardown kills active
    # playback and capture streams across TTS, Live Call, and WakeWord threads.
    return None, None


def has_usable_input_device() -> bool:
    """Return True if at least one audio input device is functional."""
    idx, _ = find_input_device()
    return idx is not None


def record_audio(
    device_idx: Optional[int] = None,
    samplerate: Optional[int] = None,
    on_level: Optional[Callable[[float, float], None]] = None,
    interactive_prompt: bool = False,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[str]:
    """
    Record audio from microphone using Voice Activity Detection (VAD).
    Automatically stops when silence is detected after speech.
    
    If device_idx and samplerate are provided, uses them directly (wake word mode).
    Otherwise, finds a device and enables push-to-talk fallback.
    Returns None if no audio device is available or recording fails.
    """
    use_push_to_talk = device_idx is None or samplerate is None

    if use_push_to_talk:
        device_idx, device_info = find_input_device()
        if device_idx is None or device_info is None:
            return None
        samplerate = int(device_info.get("default_samplerate", 16000))
        print()
        print(f"Microphone: {device_info['name']}")
        if interactive_prompt:
            try:
                input("Press Enter to start talking...")
            except (EOFError, RuntimeError):
                pass
    else:
        try:
            device_info = sd.query_devices(device_idx)
            print()
            print(f"Microphone: {device_info['name']}")
        except Exception:
            pass

    print(f"Listening... (auto-stops after {VAD_SILENCE_DURATION:.1f}s pause, or press Enter)")

    frames_queue = queue.Queue()
    stop_event = threading.Event()

    def capture_callback(indata, frame_count, time_info, status):
        if status:
            pass  # Suppress portaudio overflow spam during speech
        # Apply software digital preamp gain to boost quiet microphones
        boosted = np.clip(indata * AUDIO_INPUT_GAIN, -0.98, 0.98)
        frames_queue.put(boosted.copy())

    blocksize = 1024
    stream = sd.InputStream(
        device=device_idx,
        samplerate=samplerate,
        channels=1,
        dtype="float32",
        callback=capture_callback,
        blocksize=blocksize,
    )

    # Optional manual stop via Enter (only in interactive console mode)
    if interactive_prompt and sys.stdin is not None and sys.stdin.isatty():
        def wait_for_enter():
            try:
                input()
                stop_event.set()
            except (EOFError, RuntimeError):
                pass

        enter_thread = threading.Thread(target=wait_for_enter, daemon=True)
        enter_thread.start()

    stream.start()

    # Pre-speech buffer: store ~400ms of audio before speech onset to prevent clipping
    pre_speech_chunks = max(3, int(0.4 * samplerate / blocksize))
    pre_speech_buffer = deque(maxlen=pre_speech_chunks)

    recorded_frames = []
    state = "WAITING_FOR_SPEECH"
    speech_start_time = None
    silence_start_time = None
    start_time = time.monotonic()
    speech_indicator_shown = False
    vocal_chunks_count = 0
    consecutive_speech_chunks = 0

    # Adaptive ambient noise floor & utterance peak tracking
    noise_floor_samples = []
    noise_floor = 0.005
    speech_rms_peak = 0.0

    try:
        while not stop_event.is_set():
            if cancel_event is not None and cancel_event.is_set():
                stop_event.set()
                break
            try:
                chunk = frames_queue.get(timeout=0.05)
            except queue.Empty:
                continue

            now = time.monotonic()
            elapsed = now - start_time

            chunk_flat = chunk.flatten()
            chunk_peak = float(np.max(np.abs(chunk_flat)))
            chunk_rms = float(np.sqrt(np.mean(chunk_flat ** 2)))

            if on_level:
                try:
                    on_level(chunk_rms, chunk_peak)
                except Exception:
                    pass

            if state == "WAITING_FOR_SPEECH":
                # Track ambient noise floor continuously while idle before speech
                if len(noise_floor_samples) < 8:
                    noise_floor_samples.append(chunk_rms)
                    noise_floor = float(np.mean(noise_floor_samples))
                else:
                    # Slow EMA so gradual room noise never falsely triggers speech
                    noise_floor = 0.92 * noise_floor + 0.08 * min(chunk_rms, noise_floor * 1.5 + 0.01)

                # Dynamic speech detection threshold (energy-based)
                speech_threshold = max(VAD_MIN_THRESHOLD, noise_floor * 2.4)

                # Reject instantaneous transient clicks by requiring sustained RMS energy
                is_chunk_speech = (chunk_rms >= speech_threshold)
                is_strong_onset = (chunk_rms >= speech_threshold * 1.8 and chunk_peak >= speech_threshold * 2.2)

                if is_chunk_speech:
                    consecutive_speech_chunks += 1
                else:
                    consecutive_speech_chunks = 0

                # Trigger speaking state on strong onset or 3 consecutive vocal chunks (~190ms)
                if is_strong_onset or consecutive_speech_chunks >= 3:
                    state = "SPEAKING"
                    speech_start_time = now
                    speech_rms_peak = chunk_rms
                    vocal_chunks_count = consecutive_speech_chunks
                    if not speech_indicator_shown:
                        print(" [Speech detected...]")
                        speech_indicator_shown = True
                    # Prepend pre-speech buffer so early syllables aren't cut
                    recorded_frames.extend(pre_speech_buffer)
                    pre_speech_buffer.clear()
                    recorded_frames.append(chunk)
                else:
                    pre_speech_buffer.append(chunk)
                    # Check if user never spoke after wake word
                    if elapsed >= VAD_INITIAL_TIMEOUT:
                        print(" [No speech detected - listening timed out]")
                        stop_event.set()
                        break

            elif state == "SPEAKING":
                recorded_frames.append(chunk)
                speech_rms_peak = max(speech_rms_peak, chunk_rms)

                # Silence threshold: cleanly above ambient noise floor without dropping quiet words after a loud syllable
                silence_threshold = max(VAD_MIN_THRESHOLD * 0.85, noise_floor * 1.7, speech_rms_peak * 0.12)

                # Vocal energy check: continuous vocal sound (RMS)
                is_vocalizing = (chunk_rms >= silence_threshold)

                if is_vocalizing:
                    vocal_chunks_count += 1
                    silence_start_time = None
                else:
                    if silence_start_time is None:
                        silence_start_time = now
                    else:
                        speech_duration = now - speech_start_time
                        required_silence = VAD_SILENCE_DURATION + (0.25 if speech_duration < 2.5 else 0.0)

                        if now - silence_start_time >= required_silence:
                            print(" [Finished speaking - processing...]")
                            stop_event.set()
                            break

                # Safety max duration
                if elapsed >= VAD_MAX_DURATION:
                    print(" [Maximum recording length reached]")
                    stop_event.set()
                    break

    finally:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass

    if cancel_event is not None and cancel_event.is_set():
        return None

    if not recorded_frames:
        return None

    audio = np.concatenate(recorded_frames, axis=0)
    peak = float(np.max(np.abs(audio)))
    overall_rms = float(np.sqrt(np.mean(audio ** 2)))

    # Reject only truly empty/tiny clicks; print reason so drops are never silent
    chunk_sec = blocksize / samplerate
    total_vocal_time = vocal_chunks_count * chunk_sec
    if peak < 0.008 or overall_rms < 0.0015 or total_vocal_time < 0.10:
        print(f" [AUDIO] Ignored quiet/short clip (peak={peak:.4f}, rms={overall_rms:.4f}, vocal={total_vocal_time:.2f}s)")
        return None

    # Normalize audio volume so quiet microphones are amplified clearly for Whisper (capped at 4x boost)
    boost = min(4.0, 0.85 / peak)
    audio = np.clip(audio * boost, -1.0, 1.0)

    # Use NamedTemporaryFile instead of mktemp
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
        tmp_path = temp_file.name

    sf.write(tmp_path, audio, samplerate)
    return tmp_path
