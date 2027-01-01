"""
Audio subpackage for Yum: recording (VAD), STT (Whisper), and TTS (Kokoro).
"""

from audio.recorder import find_input_device, record_audio
from audio.stt import get_whisper, transcribe, normalize_transcription
from audio.tts import (
    get_kokoro,
    speak,
    speak_acknowledgment,
    stop_speaking,
    is_speaking,
    StreamingSpeechPlayer,
)

__all__ = [
    "find_input_device",
    "record_audio",
    "get_whisper",
    "transcribe",
    "normalize_transcription",
    "get_kokoro",
    "speak",
    "speak_acknowledgment",
    "stop_speaking",
    "is_speaking",
    "StreamingSpeechPlayer",
]
