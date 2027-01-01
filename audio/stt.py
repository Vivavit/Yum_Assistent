"""
Faster-Whisper speech-to-text integration for Yum.
"""

import base64
import ctypes
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Optional
import requests
from faster_whisper import WhisperModel

from config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    LLM_PROVIDER,
    WHISPER_MODEL_SIZE,
    WHISPER_DEVICE,
    WHISPER_COMPUTE_TYPE,
    WHISPER_FALLBACK_ENABLED,
)

_whisper_model: Optional[WhisperModel] = None
_whisper_lock = threading.RLock()
_cuda_dlls_configured = False


def _redact_secrets(text: Any) -> str:
    """Strip Gemini API keys from error messages before logging."""
    msg = str(text)
    if GEMINI_API_KEY:
        msg = msg.replace(GEMINI_API_KEY, "[REDACTED]")
    msg = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED]", msg)
    msg = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[REDACTED]", msg)
    return msg


def _configure_cuda_dlls() -> None:
    """Register local CUDA v12 runtime library directories on Windows or Linux."""
    global _cuda_dlls_configured
    if _cuda_dlls_configured:
        return
    _cuda_dlls_configured = True

    if sys.platform == "win32":
        candidate_dirs = []
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            candidate_dirs.append(Path(local_app_data) / "Programs" / "Ollama" / "lib" / "ollama" / "cuda_v12")

        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        cuda_root = Path(program_files) / "NVIDIA GPU Computing Toolkit" / "CUDA"
        if cuda_root.is_dir():
            for ver_dir in sorted(cuda_root.glob("v12*"), reverse=True):
                candidate_dirs.append(ver_dir / "bin")

        win_dll_cls = getattr(ctypes, "WinDLL", None)
        add_dll_dir = getattr(os, "add_dll_directory", None)

        for dll_dir in candidate_dirs:
            if not dll_dir.is_dir():
                continue
            dir_str = str(dll_dir)
            if callable(add_dll_dir):
                try:
                    add_dll_dir(dir_str)
                except OSError:
                    pass
            if dir_str not in os.environ.get("PATH", ""):
                os.environ["PATH"] = dir_str + os.pathsep + os.environ.get("PATH", "")
            if win_dll_cls is not None:
                for dll_name in ("cublasLt64_12.dll", "cublas64_12.dll"):
                    dll_path = dll_dir / dll_name
                    if dll_path.is_file():
                        try:
                            win_dll_cls(str(dll_path))
                        except OSError:
                            pass
        return

    if sys.platform.startswith("linux"):
        candidate_dirs = [
            Path("/usr/local/cuda/lib64"),
            Path("/usr/lib/ollama/cuda_v12"),
            Path("/usr/local/lib/ollama/cuda_v12"),
        ]
        usr_local = Path("/usr/local")
        if usr_local.is_dir():
            for ver_dir in sorted(usr_local.glob("cuda-12*"), reverse=True):
                candidate_dirs.append(ver_dir / "lib64")

        ld_entries = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(os.pathsep) if p]
        for entry in ld_entries:
            candidate_dirs.append(Path(entry))

        rtld_global = getattr(ctypes, "RTLD_GLOBAL", 0)
        seen = set()
        for lib_dir in candidate_dirs:
            dir_str = str(lib_dir)
            if dir_str in seen or not lib_dir.is_dir():
                continue
            seen.add(dir_str)
            if dir_str not in ld_entries:
                ld_entries.insert(0, dir_str)
            for so_name in ("libcublasLt.so.12", "libcublas.so.12"):
                so_path = lib_dir / so_name
                if so_path.is_file():
                    try:
                        ctypes.CDLL(str(so_path), mode=rtld_global)
                    except OSError:
                        pass

        if ld_entries:
            os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(ld_entries)


def get_whisper() -> WhisperModel:
    """Lazy-load Whisper model with automatic CPU fallback if CUDA/cuBLAS libraries are missing."""
    global _whisper_model
    if _whisper_model is not None:
        return _whisper_model

    with _whisper_lock:
        if _whisper_model is None:
            import numpy as np
            device = WHISPER_DEVICE
            compute_type = WHISPER_COMPUTE_TYPE
            if device != "cpu":
                _configure_cuda_dlls()
            print(f"Loading Whisper ({WHISPER_MODEL_SIZE} on {device}/{compute_type})...")
            try:
                model = WhisperModel(
                    WHISPER_MODEL_SIZE,
                    device=device,
                    compute_type=compute_type,
                    cpu_threads=6 if device == "cpu" else 0,
                )
                # If CUDA requested, probe with a tiny silent frame to verify cuBLAS DLLs (cublas64_12.dll) load
                if device != "cpu":
                    probe_segs, _ = model.transcribe(np.zeros(1600, dtype=np.float32))
                    list(probe_segs)
                _whisper_model = model
                print(f"Whisper ({WHISPER_MODEL_SIZE}) ready on {device}/{compute_type}.")
            except Exception as err:
                if device != "cpu":
                    print(f"GPU CUDA load/DLL warning ({err}). Falling back smoothly to CPU int8...")
                    _whisper_model = WhisperModel(
                        WHISPER_MODEL_SIZE,
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=6,
                    )
                    print(f"Whisper ({WHISPER_MODEL_SIZE}) ready on CPU int8.")
                else:
                    raise
        return _whisper_model


# Known Whisper hallucinations triggered by low SNR, silence, or background music
HALLUCINATED_PATTERNS = [
    re.compile(r"^thanks?\s+(you\s+)?for\s+watching[.!?,]*$", re.IGNORECASE),
    re.compile(r"^let\s+me\s+know\s+in\s+the\s+comments?(?:\s+below)?[.!?,]*$", re.IGNORECASE),
    re.compile(r"^please\s+like\s+and\s+subscribe[.!?,]*$", re.IGNORECASE),
    re.compile(r"^like\s+and\s+subscribe[.!?,]*$", re.IGNORECASE),
    re.compile(r"^subscribe\s+to\s+(?:my\s+)?channel[.!?,]*$", re.IGNORECASE),
    re.compile(r"^see\s+you\s+(?:in\s+the\s+next\s+video|next\s+time)[.!?,]*$", re.IGNORECASE),
    re.compile(r"^(?:subtitles?\s+by|transcript\s+by|translated\s+by).*", re.IGNORECASE),
    re.compile(r"^[.\s,?!-]+$"),
    # Keep lone "you" phantom filtered, but allow "bye" / "thank you" for follow-up dismissal.
    re.compile(r"^you[.!]?$", re.IGNORECASE),
]


def collapse_repeated_phrases(text: str) -> str:
    """Collapse repetitive loops generated by Whisper (e.g. 'check the screen, check the screen...')."""
    # Detect phrase repeating 3+ times
    pattern = re.compile(r'(\b[a-zA-Z\s]{3,30}\b)(?:[,.\s]+\1){2,}', re.IGNORECASE)
    match = pattern.search(text)
    if match:
        phrase = match.group(1).strip()
        text = pattern.sub(phrase, text)
    return text.strip()


def normalize_transcription(text: str) -> str:
    """Correct predictable Whisper variants and filter phantom hallucinations."""
    if not text:
        return ""

    cleaned = text.strip()

    # Check for known phantom subtitle hallucinations
    for pat in HALLUCINATED_PATTERNS:
        if pat.match(cleaned):
            return ""

    # Collapse repetitive hallucination loops
    cleaned = collapse_repeated_phrases(cleaned)

    replacements = {
        "braille browser": "Brave browser",
        "brave browser": "Brave browser",
        "brave": "Brave",
        "visual studio cold": "Visual Studio Code",
        "visual studio code": "Visual Studio Code",
    }

    normalized_text = cleaned
    for source, target in replacements.items():
        normalized_text = normalized_text.replace(source, target)
        normalized_text = normalized_text.replace(source.title(), target)

    # Fix common phonetic mishearings for assistant name, PC sleep & alarms
    normalized_text = re.sub(r"\bhey\s+young\b", "Hey Yum", normalized_text, flags=re.IGNORECASE)
    normalized_text = re.sub(
        r"\bput\s+(my|the)\s+(pc|computer)\s+(?:into|to)\s+(?:a\s+)?(?:slip|flip)\b",
        r"put \1 \2 to sleep",
        normalized_text,
        flags=re.IGNORECASE,
    )
    return normalized_text


def _transcribe_with_gemini(audio_path: str) -> Optional[str]:
    """Transcribe a WAV audio file via Gemini generateContent, returning None on error."""
    try:
        import numpy as np
        import soundfile as sf
        samples, _ = sf.read(audio_path, dtype="float32")
        if samples.size == 0 or float(np.sqrt(np.mean(np.square(samples)))) < 0.0015:
            return ""

        with open(audio_path, "rb") as f:
            b64_audio = base64.b64encode(f.read()).decode("ascii")

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "Transcribe ONLY clearly spoken human speech in plain text. "
                                "Output ONLY the exact spoken words, or an empty string if there is "
                                "only silence or background noise."
                            )
                        },
                        {"inline_data": {"mime_type": "audio/wav", "data": b64_audio}},
                    ]
                }
            ]
        }
        resp = requests.post(
            url,
            headers={"x-goog-api-key": GEMINI_API_KEY},
            json=payload,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    except Exception as err:
        print(f"[STT] Gemini STT failed ({_redact_secrets(err)}), falling back to Whisper.")
        return None


def _collect_valid_text(segments) -> str:
    """Extract segment text while preserving all genuine user speech segments."""
    valid_texts = []
    for seg in segments:
        no_speech = getattr(seg, "no_speech_prob", 0.0)
        avg_logprob = getattr(seg, "avg_logprob", 0.0)
        # Only drop segments that are clearly phantom silence (> 85% silence AND very poor logprob < -2.0)
        if no_speech > 0.85 and avg_logprob < -2.0:
            continue
        t = seg.text.strip()
        if t:
            valid_texts.append(t)
    return " ".join(valid_texts).strip()


def transcribe(audio_path: str) -> str:
    """Transcribe an audio file using Gemini (when active) or Whisper, normalizing recognized text."""
    global _whisper_model
    try:
        if LLM_PROVIDER in ("gemini", "gemini_live") and GEMINI_API_KEY:
            gemini_text = _transcribe_with_gemini(audio_path)
            if gemini_text is not None:
                return normalize_transcription(gemini_text)
            if not WHISPER_FALLBACK_ENABLED:
                return ""

        model = get_whisper()
        try:
            segments, info = model.transcribe(
                audio_path,
                language="en",
                beam_size=1,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=450, speech_pad_ms=300),
                temperature=0.0,
                condition_on_previous_text=False,
                initial_prompt=(
                    "Hey Yum, set a timer, set an alarm for 10 minutes, open browser, open Brave, "
                    "open Notepad and write, play a song on YouTube, put my PC to sleep, lock my PC, "
                    "check the screen, explain machine learning."
                ),
            )
            text = _collect_valid_text(segments)
        except Exception as err:
            err_msg = str(err).lower()
            if "cublas" in err_msg or "cuda" in err_msg or "cudnn" in err_msg:
                print(f"CUDA transcription error ({err}). Retrying with CPU int8 immediately...")
                with _whisper_lock:
                    _whisper_model = WhisperModel(WHISPER_MODEL_SIZE, device="cpu", compute_type="int8", cpu_threads=6)
                    cpu_model = _whisper_model
                segments, info = cpu_model.transcribe(
                    audio_path,
                    language="en",
                    beam_size=1,
                    vad_filter=True,
                    vad_parameters=dict(min_silence_duration_ms=450, speech_pad_ms=300),
                    temperature=0.0,
                    condition_on_previous_text=False,
                    initial_prompt=(
                        "Hey Yum, set a timer, set an alarm for 10 minutes, open browser, open Brave, "
                        "open Notepad and write, play a song on YouTube, put my PC to sleep, lock my PC, "
                        "check the screen, explain machine learning."
                    ),
                )
                text = _collect_valid_text(segments)
            else:
                raise

        return normalize_transcription(text)

    finally:
        try:
            os.remove(audio_path)
        except OSError:
            pass
