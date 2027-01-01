"""
Kokoro ONNX text-to-speech engine for Yum.
Supports single-utterance speech and streaming sentence-by-sentence queue playback.
"""

import queue
import re
import threading
from typing import Dict, List, Optional
from kokoro_onnx import Kokoro
import sounddevice as sd

from config import (
    TTS_PROVIDER,
    EDGE_TTS_VOICE,
    GEMINI_API_KEY,
    GEMINI_TTS_MODEL,
    GEMINI_TTS_VOICE,
    KOKORO_MODEL,
    KOKORO_VOICES,
    KOKORO_VOICE,
    KOKORO_SPEED,
)

VOICE_OPTIONS: List[Dict[str, str]] = [
    {"id": "af_heart", "name": "Heart — Warm US Female"},
    {"id": "af_bella", "name": "Bella — Expressive US Female"},
    {"id": "af_nicole", "name": "Nicole — Soft US Female"},
    {"id": "af_aoede", "name": "Aoede — Bright US Female"},
    {"id": "af_sky", "name": "Sky — Crisp US Female"},
    {"id": "af_sarah", "name": "Sarah — Calm US Female"},
    {"id": "bf_alice", "name": "Alice — British Female"},
    {"id": "bf_emma", "name": "Emma — Warm British Female"},
    {"id": "am_michael", "name": "Michael — Natural US Male"},
    {"id": "am_adam", "name": "Adam — Deep US Male"},
    {"id": "bm_george", "name": "George — British Male"},
    {"id": "bm_lewis", "name": "Lewis — British Male"},
]
EDGE_VOICE_OPTIONS: List[Dict[str, str]] = [
    {"id": "en-US-AriaNeural", "name": "Aria — Expressive US Female (Edge)"},
    {"id": "en-US-AvaNeural", "name": "Ava — Warm Natural US Female (Edge)"},
    {"id": "en-US-EmmaNeural", "name": "Emma — Friendly US Female (Edge)"},
    {"id": "en-US-AndrewNeural", "name": "Andrew — Natural US Male (Edge)"},
    {"id": "en-US-BrianNeural", "name": "Brian — Calm US Male (Edge)"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia — British Female (Edge)"},
    {"id": "en-GB-RyanNeural", "name": "Ryan — British Male (Edge)"},
]
GEMINI_VOICE_OPTIONS: List[Dict[str, str]] = [
    {"id": "Callirrhoe", "name": "Callirrhoe — Easy-going Companion (Gemini)"},
    {"id": "Autonoe", "name": "Autonoe — Bright & Enthusiastic (Gemini)"},
    {"id": "Leda", "name": "Leda — Youthful & Warm (Gemini)"},
    {"id": "Zephyr", "name": "Zephyr — Lively & Upbeat (Gemini)"},
    {"id": "Puck", "name": "Puck — Playful & Friendly (Gemini)"},
    {"id": "Fenrir", "name": "Fenrir — Excitable & Expressive (Gemini)"},
    {"id": "Achird", "name": "Achird — Warm Companion Male (Gemini)"},
    {"id": "Aoede", "name": "Aoede — Breezy & Light (Gemini)"},
    {"id": "Kore", "name": "Kore — Firm & Clear (Gemini)"},
    {"id": "Charon", "name": "Charon — Calm & Steady (Gemini)"},
]
if GEMINI_TTS_VOICE and all(v["id"].lower() != GEMINI_TTS_VOICE.lower() for v in GEMINI_VOICE_OPTIONS):
    GEMINI_VOICE_OPTIONS.insert(0, {"id": GEMINI_TTS_VOICE, "name": f"{GEMINI_TTS_VOICE} — Active .env Voice (Gemini)"})

AVAILABLE_VOICES = [v["id"] for v in VOICE_OPTIONS]
_active_provider: str = TTS_PROVIDER if TTS_PROVIDER in ("kokoro", "edge", "gemini") else "kokoro"
if _active_provider == "edge":
    _active_voice: str = EDGE_TTS_VOICE or "en-US-AriaNeural"
elif _active_provider == "gemini":
    _active_voice = GEMINI_TTS_VOICE or "Aoede"
else:
    _active_voice = KOKORO_VOICE if KOKORO_VOICE in AVAILABLE_VOICES else "bf_alice"


def _redact_secrets(text: object) -> str:
    """Strip Gemini API keys from error strings before logging."""
    msg = str(text)
    if GEMINI_API_KEY:
        msg = msg.replace(GEMINI_API_KEY, "[REDACTED]")
    msg = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED]", msg)
    msg = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[REDACTED]", msg)
    return msg


def _emit_bridge_state(state: str, details: Optional[Dict] = None) -> None:
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
        if bridge is not None:
            bridge.emit_state(state, details)
    except Exception:
        pass


def _synthesize_edge(text: str, voice: str):
    """Synthesize speech using edge-tts (requires `pip install edge-tts`). Returns (samples, sample_rate)."""
    import asyncio
    import io
    import edge_tts
    import soundfile as sf

    async def _run() -> bytes:
        communicate = edge_tts.Communicate(text, voice)
        buf = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    mp3_bytes = asyncio.run(_run())
    if not mp3_bytes:
        raise RuntimeError("edge-tts returned empty audio.")
    samples, sample_rate = sf.read(io.BytesIO(mp3_bytes), dtype="float32")
    return samples, sample_rate


def _synthesize_gemini(text: str, voice: str):
    """Synthesize speech via Gemini TTS REST API. Returns (samples, sample_rate)."""
    import base64
    import io
    import re as _re
    import time
    import numpy as np
    import requests
    import soundfile as sf

    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    # Try primary Gemini TTS model, then legit sibling Gemini TTS models on quota/availability errors
    fallback_models = [GEMINI_TTS_MODEL, "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
    seen = set()
    models_to_try = [m for m in fallback_models if m and not (m in seen or seen.add(m))]

    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice},
                }
            },
        },
    }

    last_error = "no response"
    resp = None
    for model_name in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        try:
            resp = requests.post(
                url,
                headers={"x-goog-api-key": GEMINI_API_KEY},
                json=payload,
                timeout=45,
            )
        except requests.RequestException as err:
            last_error = _redact_secrets(err)
            continue
        if resp.status_code == 200:
            if model_name != GEMINI_TTS_MODEL:
                print(f"[TTS] {GEMINI_TTS_MODEL} unavailable, used {model_name}.")
            break
        last_error = f"HTTP {resp.status_code}: {_redact_secrets(resp.text[:160])}"
        if resp.status_code in (429, 404, 503):
            print(f"[TTS] {model_name} returned {resp.status_code}, trying next Gemini TTS model...")
            continue
        break

    if resp is None or resp.status_code != 200:
        raise RuntimeError(f"Gemini TTS failed across models: {_redact_secrets(last_error)}")

    data = resp.json()
    parts = (
        (data.get("candidates") or [{}])[0]
        .get("content", {})
        .get("parts") or []
    )
    inline = next((p.get("inlineData") for p in parts if p.get("inlineData")), None)
    if not inline or not inline.get("data"):
        raise RuntimeError("Gemini TTS returned no audio data.")

    audio_bytes = base64.b64decode(inline["data"])
    mime_type = (inline.get("mimeType") or "").lower()

    # Gemini 3.8 TTS returns a complete audio/wav container with metadata chunks;
    # decode it properly so header/footer bytes are never played as raw PCM noise.
    if audio_bytes.startswith(b"RIFF") or "wav" in mime_type or "mpeg" in mime_type or "mp3" in mime_type or "ogg" in mime_type:
        samples, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        return samples, int(sample_rate)

    # Fallback for raw PCM (audio/L16;rate=24000)
    rate_match = _re.search(r"rate=(\d+)", mime_type)
    sample_rate = int(rate_match.group(1)) if rate_match else 24000
    samples = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    return samples, sample_rate


def _synthesize_text(text: str, voice: str, sentence_pause: float = 0.22, clause_pause: float = 0.09):
    """Dispatch TTS synthesis to the configured provider with automatic Kokoro fallback."""
    provider = _active_provider
    if provider == "edge":
        try:
            return _synthesize_edge(text, voice)
        except Exception as err:
            print(f"[TTS] edge-tts unavailable ({err}), falling back to Kokoro.")
            provider = "kokoro"
    elif provider == "gemini":
        try:
            return _synthesize_gemini(text, voice)
        except Exception as err:
            print(f"[TTS] Gemini TTS unavailable ({_redact_secrets(err)}), falling back to Kokoro.")
            provider = "kokoro"

    engine = get_kokoro()
    kokoro_voice = voice if voice in AVAILABLE_VOICES else (KOKORO_VOICE if KOKORO_VOICE in AVAILABLE_VOICES else "bf_alice")
    return engine.create(
        text,
        voice=kokoro_voice,
        speed=KOKORO_SPEED,
        lang=_get_voice_lang(kokoro_voice),
        sentence_pause=sentence_pause,
        clause_pause=clause_pause,
    )


def get_voices_metadata() -> List[Dict[str, str]]:
    """Return structured voice metadata for UI settings dropdown."""
    from config import LLM_PROVIDER
    if LLM_PROVIDER == "gemini_live" or _active_provider == "gemini":
        return list(GEMINI_VOICE_OPTIONS)
    if _active_provider == "edge":
        return list(EDGE_VOICE_OPTIONS)
    return list(VOICE_OPTIONS)


def _get_voice_lang(voice_id: str) -> str:
    """Match phonemizer language code to the active Kokoro voice prefix."""
    v = (voice_id or "").lower()
    if v.startswith(("bf_", "bm_")):
        return "en-gb"
    return "en-us"


def _clean_text_for_tts(text: str) -> str:
    """Strip markdown/URLs/symbols and normalize pauses so Kokoro speaks conversationally."""
    if not text:
        return ""
    cleaned = text.strip()
    # Replace fenced code blocks with spoken summary
    cleaned = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", cleaned)
    # Replace markdown links [label](url) -> label
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Replace bare URLs with a brief spoken phrase
    cleaned = re.sub(r"https?://\S+", "that link", cleaned)
    # Strip markdown emphasis, inline code, headings, and list bullets
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", cleaned)
    cleaned = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
    # Remove emoji / non-printable unicode while keeping standard punctuation & smart quotes
    cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", cleaned)
    # Normalize dashes and ellipses into smooth spoken pauses
    cleaned = cleaned.replace("—", ", ").replace("–", ", ").replace("...", ", ")
    cleaned = cleaned.replace("’", "'").replace("“", '"').replace("”", '"')
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def get_active_voice() -> str:
    """Return currently active Kokoro voice."""
    return _active_voice


def set_active_voice(voice_name: str) -> bool:
    """Set the active Kokoro voice."""
    global _active_voice
    clean = (voice_name or "").strip()
    if clean:
        _active_voice = clean
        print(f"[TTS] Voice switched to: {_active_voice}")
        return True
    return False


_kokoro: Optional[Kokoro] = None
_tts_lock = threading.RLock()
_state_lock = threading.Lock()
_is_speaking = False
_speaking_gen = 0
_current_player: Optional["StreamingSpeechPlayer"] = None


def get_kokoro() -> Kokoro:
    """Lazy-load Kokoro ONNX model on first use."""
    global _kokoro
    if _kokoro is None:
        with _tts_lock:
            if _kokoro is None:
                print("Loading Kokoro...")
                _kokoro = Kokoro(
                    str(KOKORO_MODEL),
                    str(KOKORO_VOICES),
                )
    return _kokoro


def is_speaking() -> bool:
    """Check if audio playback is actively playing."""
    with _state_lock:
        return _is_speaking


def stop_speaking() -> None:
    """Immediately stop all current audio playback and clear queued speech (Barge-In)."""
    global _is_speaking, _current_player, _speaking_gen
    with _state_lock:
        _speaking_gen += 1
        _is_speaking = False
        player = _current_player
        _current_player = None
    try:
        sd.stop()
    except Exception:
        pass

    if player is not None:
        player.cancel(wait=True)


def speak(text: str) -> None:
    """Synthesize text and play audio directly through sounddevice without disk writes."""
    global _is_speaking, _speaking_gen, _current_player
    if not text or not text.strip():
        if not is_speaking():
            _emit_bridge_state("idle")
        return

    spoken_text = _clean_text_for_tts(text)
    print(f"Yum: {text}")

    # Cancel any prior streaming player before starting single-shot speech.
    with _state_lock:
        prior_player = _current_player
        _current_player = None
    if prior_player is not None:
        prior_player.cancel(wait=True)

    bridge = None
    try:
        from server.bridge import get_bridge
        bridge = get_bridge()
    except Exception:
        bridge = None

    with _state_lock:
        _speaking_gen += 1
        my_gen = _speaking_gen
        _is_speaking = True

    if bridge is not None:
        try:
            bridge.emit_state("speaking", {"text": text})
        except Exception:
            pass

    try:
        if spoken_text:
            with _tts_lock:
                samples, sample_rate = _synthesize_text(
                    spoken_text,
                    voice=_active_voice,
                    sentence_pause=0.22,
                    clause_pause=0.09,
                )

                with _state_lock:
                    should_play = _is_speaking and _speaking_gen == my_gen
                if should_play:
                    # Play audio directly in-memory
                    sd.play(samples, sample_rate)
                    sd.wait()

    except Exception as error:
        print(f"TTS error: {_redact_secrets(error)}")
    finally:
        with _state_lock:
            was_interrupted = not (_is_speaking and _speaking_gen == my_gen)
            if _speaking_gen == my_gen:
                _is_speaking = False
            still_idle = not _is_speaking
        if bridge is not None:
            if not was_interrupted:
                try:
                    bridge.emit_assistant_response(text)
                except Exception:
                    pass
            if still_idle:
                try:
                    bridge.emit_state("idle")
                except Exception:
                    pass


def speak_acknowledgment(text: str = "Yeah?") -> None:
    """Play a sci-fi acknowledgment chirp and interrupt any ongoing speech (Barge-in)."""
    # 1. Immediately halt any ongoing TTS playback (Barge-in)
    if is_speaking():
        stop_speaking()
    
    # 2. Play the sci-fi chirp
    try:
        from scipy.io import wavfile
        import os
        from config import PROJECT_ROOT
        chirp_path = PROJECT_ROOT / "audio" / "chirp.wav"
        if chirp_path.exists():
            fs, data = wavfile.read(str(chirp_path))
            sd.play(data, fs)
            sd.wait()
    except Exception as error:
        print(f"TTS acknowledgment error: {error}")


class StreamingSpeechPlayer:
    """
    Consumes sentences from a queue, pre-synthesizes audio ahead of playback in a background thread,
    and plays audio sequentially in lockstep with UI subtitles.
    Guarantees zero synthesis latency between sentences and immediate speech-text synchronization.
    Supports instant cancellation/barge-in.
    """

    def __init__(self):
        self.text_queue: queue.Queue = queue.Queue()
        self.audio_queue: queue.Queue = queue.Queue(maxsize=8)
        self.synth_thread = threading.Thread(target=self._synth_loop, daemon=True, name="TTSSynthThread")
        self.play_thread = threading.Thread(target=self._play_loop, daemon=True, name="TTSPlayThread")
        self.started = False
        self.cancelled = False
        self.error: Optional[Exception] = None
        self._gen = 0

    def start(self):
        global _current_player, _is_speaking, _speaking_gen
        with _state_lock:
            prior_player = _current_player if _current_player is not self else None
            if prior_player is not None:
                _current_player = None
        if prior_player is not None:
            prior_player.cancel(wait=True)

        start_threads = False
        with _state_lock:
            _speaking_gen += 1
            self._gen = _speaking_gen
            _current_player = self
            _is_speaking = True
            if not self.started:
                self.started = True
                start_threads = True
        if start_threads:
            self.synth_thread.start()
            self.play_thread.start()

    def enqueue_sentence(self, sentence: str):
        if not self.cancelled and sentence and sentence.strip():
            self.text_queue.put(sentence.strip())

    @staticmethod
    def _drain_queue(q: queue.Queue) -> None:
        while True:
            try:
                q.get_nowait()
                q.task_done()
            except queue.Empty:
                break

    def _put_audio_or_abort(self, item) -> bool:
        while not self.cancelled:
            try:
                self.audio_queue.put(item, timeout=0.1)
                return True
            except queue.Full:
                continue
        return False

    def cancel(self, wait: bool = True):
        """Immediately stop playback, discard queued sentences, and join worker threads."""
        global _is_speaking, _current_player
        self.cancelled = True
        with _state_lock:
            if _current_player is self:
                _current_player = None
            if _speaking_gen == self._gen:
                _is_speaking = False
        try:
            sd.stop()
        except Exception:
            pass

        # Drain queues and push non-blocking sentinels so worker threads wake immediately
        self._drain_queue(self.text_queue)
        self._drain_queue(self.audio_queue)
        for q in (self.text_queue, self.audio_queue):
            try:
                q.put_nowait(None)
            except queue.Full:
                pass

        if wait and self.started:
            cur = threading.current_thread()
            for t in (self.play_thread, self.synth_thread):
                if t.is_alive() and t is not cur:
                    t.join(timeout=2.0)

    def finish(self):
        """Signal that no more sentences will arrive and wait for audio playback to complete."""
        global _is_speaking, _current_player
        if not self.cancelled:
            self.text_queue.put(None)
        if self.started:
            cur = threading.current_thread()
            join_timeout = 2.0 if self.cancelled else None
            if self.synth_thread.is_alive() and self.synth_thread is not cur:
                self.synth_thread.join(timeout=join_timeout)
            if self.play_thread.is_alive() and self.play_thread is not cur:
                self.play_thread.join(timeout=join_timeout)

        emit_idle = False
        with _state_lock:
            if _current_player is self:
                _current_player = None
            if _speaking_gen == self._gen:
                _is_speaking = False
                emit_idle = True
        if emit_idle:
            _emit_bridge_state("idle")

    def _synth_loop(self):
        """Pre-synthesizes audio for enqueued sentences in advance of playback."""
        while not self.cancelled:
            try:
                item = self.text_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if item is None or self.cancelled:
                self.text_queue.task_done()
                self._put_audio_or_abort(None)
                break

            try:
                cleaned_item = _clean_text_for_tts(item)
                if not cleaned_item:
                    continue
                with _tts_lock:
                    if self.cancelled:
                        self._put_audio_or_abort(None)
                        break
                    samples, sample_rate = _synthesize_text(
                        cleaned_item,
                        voice=_active_voice,
                        sentence_pause=0.20,
                        clause_pause=0.08,
                    )
                if not self.cancelled:
                    self._put_audio_or_abort((item, samples, sample_rate))
            except Exception as error:
                if not self.cancelled:
                    print(f"[Streaming TTS synth error]: {_redact_secrets(error)}")
                self.error = error
            finally:
                self.text_queue.task_done()

    def _play_loop(self):
        """Plays pre-synthesized audio chunks seamlessly and emits subtitle events in exact sync."""
        global _is_speaking
        try:
            while not self.cancelled:
                try:
                    chunk = self.audio_queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                if chunk is None or self.cancelled:
                    self.audio_queue.task_done()
                    break

                item, samples, sample_rate = chunk
                try:
                    with _state_lock:
                        still_owner = (not self.cancelled) and (_speaking_gen == self._gen)
                        if still_owner:
                            _is_speaking = True
                    if not still_owner:
                        break
                    _emit_bridge_state("speaking", {"text": item})
                    sd.play(samples, sample_rate)
                    sd.wait()
                except Exception as error:
                    if not self.cancelled:
                        print(f"[Streaming TTS play error]: {_redact_secrets(error)}")
                    self.error = error
                finally:
                    self.audio_queue.task_done()
        finally:
            with _state_lock:
                if _speaking_gen == self._gen:
                    _is_speaking = False
