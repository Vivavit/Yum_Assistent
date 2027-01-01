"""
Centralized configuration for Yum.
Loads from environment variables (.env) with sensible defaults.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

from version import APP_NAME, APP_VERSION, BUILD_CHANNEL

PROJECT_ROOT = Path(__file__).resolve().parent

# Load .env from the project root (independent of CWD)
load_dotenv(PROJECT_ROOT / ".env")


def _get_bool(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.lower() in ("1", "true", "yes", "on")


def _get_int(key: str, default: int) -> int:
    val = os.getenv(key)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _get_float(key: str, default: float) -> float:
    val = os.getenv(key)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _get_path(key: str, default: Path) -> Path:
    val = os.getenv(key)
    if not val or not val.strip():
        return default
    p = Path(val.strip()).expanduser()
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p.resolve()


# ============================================================
# GENERAL
# ============================================================

SETUP_COMPLETED = _get_bool("SETUP_COMPLETED", False)
USER_NAME = os.getenv("USER_NAME", "").strip()
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL",
    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
).strip()
GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts").strip()
GEMINI_TTS_VOICE = os.getenv("GEMINI_TTS_VOICE", "Aoede").strip()
GEMINI_LIVE_MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-4-live").strip()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_EMBED_URL = os.getenv("OLLAMA_EMBED_URL", "http://localhost:11434/api/embeddings")
OLLAMA_MAIN_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:9b")
OLLAMA_FAST_MODEL = os.getenv("OLLAMA_FAST_MODEL", OLLAMA_MAIN_MODEL)
OLLAMA_BRAIN_MODEL = os.getenv("OLLAMA_BRAIN_MODEL", OLLAMA_MAIN_MODEL)
OLLAMA_MODEL = OLLAMA_MAIN_MODEL
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen3-vl:8b")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text:latest")
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "3m")
STUDY_IDLE_MINUTES = _get_int("STUDY_IDLE_MINUTES", 5)

def _detect_whisper_device() -> tuple[str, str]:
    dev = os.getenv("WHISPER_DEVICE")
    comp = os.getenv("WHISPER_COMPUTE_TYPE")
    if dev and comp:
        return dev, comp
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "int8_float16"
    except Exception:
        pass
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda", "int8_float16"
    except Exception:
        pass
    return "cpu", "int8"


_auto_device, _auto_compute = _detect_whisper_device()
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "small.en")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE") or _auto_device
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE") or _auto_compute
WHISPER_FALLBACK_ENABLED = _get_bool("WHISPER_FALLBACK_ENABLED", LLM_PROVIDER != "gemini_live")

TTS_PROVIDER = os.getenv("TTS_PROVIDER", "kokoro").strip().lower()
EDGE_TTS_VOICE = os.getenv("EDGE_TTS_VOICE", "en-US-AriaNeural").strip()
KOKORO_MODEL = _get_path("KOKORO_MODEL", PROJECT_ROOT / "tts" / "kokoro-v1.0.onnx")
KOKORO_VOICES = _get_path("KOKORO_VOICES", PROJECT_ROOT / "tts" / "voices-v1.0.bin")
KOKORO_VOICE = os.getenv("KOKORO_VOICE", "bf_alice")
KOKORO_SPEED = _get_float("KOKORO_SPEED", 1.03)

MIC_ENABLED = _get_bool("MIC_ENABLED", True)
INPUT_DEVICE_NAME_HINT = os.getenv("INPUT_DEVICE_NAME_HINT", "")
EXCLUDED_INPUT_DEVICE_HINTS = tuple(
    h.strip()
    for h in os.getenv("EXCLUDED_INPUT_DEVICE_HINTS", "voicemod,virtual audio,vad wave").split(",")
    if h.strip()
)

MAX_TOOL_ROUNDS = _get_int("MAX_TOOL_ROUNDS", 10)
CONFIRMATION_TIMEOUT_SECONDS = _get_int("CONFIRMATION_TIMEOUT_SECONDS", 90)
BROWSER_CONFIRMATION_TIMEOUT_SECONDS = _get_int("BROWSER_CONFIRMATION_TIMEOUT_SECONDS", 90)
VISION_REQUEST_TIMEOUT_SECONDS = _get_int("VISION_REQUEST_TIMEOUT_SECONDS", 600)
MAX_HISTORY_MESSAGES = _get_int("MAX_HISTORY_MESSAGES", 20)
MAX_TOOL_RESULT_CHARS = _get_int("MAX_TOOL_RESULT_CHARS", 1500)

AUDIT_LOG_PATH = _get_path("AUDIT_LOG_PATH", PROJECT_ROOT / "logs" / "yum_audit.log")

# ============================================================
# BROWSER CONFIGURATION
# ============================================================

# Dedicated automation profile; never default to the user's live browser profile
BROWSER_PROFILE_DIR = _get_path("BROWSER_PROFILE_DIR", PROJECT_ROOT / "browser" / "profile")
BROWSER_DOWNLOAD_DIR = _get_path("BROWSER_DOWNLOAD_DIR", PROJECT_ROOT / "browser" / "downloads")
BROWSER_HEADLESS = _get_bool("BROWSER_HEADLESS", False)
BROWSER_DEFAULT = os.getenv("BROWSER_DEFAULT", "chromium")
BROWSER_NAVIGATION_TIMEOUT = _get_int("BROWSER_NAVIGATION_TIMEOUT", 30000)
BROWSER_MAX_TEXT = _get_int("BROWSER_MAX_TEXT", 15000)
BROWSER_MAX_WAIT_SECONDS = _get_int("BROWSER_MAX_WAIT_SECONDS", 30)
BROWSER_MAX_TABS = _get_int("BROWSER_MAX_TABS", 10)
BROWSER_DOWNLOAD_TIMEOUT = _get_int("BROWSER_DOWNLOAD_TIMEOUT", 60000)
BROWSER_AUTO_DISMISS_OVERLAYS = _get_bool("BROWSER_AUTO_DISMISS_OVERLAYS", True)

BROWSER_OVERLAY_SELECTORS = [
    'button:has-text("Accept all")',
    'button[aria-label*="Accept all"]',
    '#onetrust-accept-btn-handler',
    '.fc-cta-consent',
    'button.fc-button.fc-cta-consent',
    'button:has-text("Accept")',
    'button:has-text("I agree")',
    'button:has-text("Allow all")',
    '[data-testid="close-button"]',
    '.paywall-close',
]

BROWSER_CONSEQUENTIAL_CLICK_PATTERNS = [
    r"(buy|purchase|order|pay|checkout|submit|send|post|publish|delete|remove|confirm|approve|authorize)"
]

BROWSER_SENSITIVE_FIELD_PATTERNS = [
    r"(password|credit|card|cvv|ssn|secret|token|api\.key)"
]

# ============================================================
# WAKE WORD CONFIGURATION (OpenWakeWord)
# ============================================================

OWW_ENABLED = _get_bool("OWW_ENABLED", True)
OWW_THRESHOLD = _get_float("OWW_THRESHOLD", 0.20)  # Lowered from 0.35 so natural speaking volume triggers without screaming
OWW_INPUT_GAIN = _get_float("OWW_INPUT_GAIN", 8.0)  # High-gain digital preamp ceiling for quiet microphones
AUDIO_INPUT_GAIN = _get_float("AUDIO_INPUT_GAIN", 2.5)  # Software digital preamp boost for recording
_DEFAULT_YUM_MODEL = PROJECT_ROOT / "models" / "wake_word" / "yum.onnx"
OWW_MODEL_PATH = _get_path("OWW_MODEL_PATH", _DEFAULT_YUM_MODEL if _DEFAULT_YUM_MODEL.exists() else None)
OWW_INFERENCE_FRAMEWORK = os.getenv("OWW_INFERENCE_FRAMEWORK", "onnx")
OWW_SAMPLE_RATE = 16000  # OpenWakeWord requires 16kHz
OWW_FRAME_SIZE = 1280    # 1280 samples @ 16kHz = 80ms frames

# Keep this unchanged
WAKE_WORD_ACKNOWLEDGMENT = os.getenv("WAKE_WORD_ACKNOWLEDGMENT", "Yeah?")

# ============================================================
# HOTKEY CONFIGURATION
# ============================================================

HOTKEY_ENABLED = _get_bool("HOTKEY_ENABLED", True)
HOTKEY_COMBINATION = os.getenv("HOTKEY_COMBINATION", "win+alt")

# ============================================================
# VOICE ACTIVITY DETECTION (VAD)
# ============================================================

VAD_SILENCE_DURATION = _get_float("VAD_SILENCE_DURATION", 2.8)  # 2.8s pause allowed so user can think without cutoff
VAD_INITIAL_TIMEOUT = _get_float("VAD_INITIAL_TIMEOUT", 6.0)    # 6.0s wait time after wake word
VAD_MAX_DURATION = _get_float("VAD_MAX_DURATION", 45.0)         # 45s maximum recording duration
VAD_MIN_THRESHOLD = _get_float("VAD_MIN_THRESHOLD", 0.008)      # Sensitive threshold so soft speech & 'uhhh' are captured

# ============================================================
# MEMORY CONFIGURATION
# ============================================================

MEMORY_ENABLED = _get_bool("MEMORY_ENABLED", True)
MEMORY_DB_PATH = _get_path("MEMORY_DB_PATH", PROJECT_ROOT / "data" / "yum_memory.db")
MAX_CONTEXT_FACTS = _get_int("MAX_CONTEXT_FACTS", 20)
SUMMARY_INTERVAL = _get_int("SUMMARY_INTERVAL", 10)
TODOS_FILE_PATH = _get_path("TODOS_FILE_PATH", PROJECT_ROOT / "data" / "todos.json")

# ============================================================
# APPLICATIONS
# ============================================================

APPLICATIONS = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "file explorer": [
        os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"),
            "explorer.exe",
        )
    ],
    "chrome": ["chrome.exe"],
    "vs code": ["code"],
    "brave": ["brave.exe"],
    "telegram": ["Telegram.exe"],
}

YUM_WORKSPACE_ROOT = _get_path("YUM_WORKSPACE_ROOT", Path.home() / "YumWorkspace")
YUM_PROJECTS_DIR = _get_path("YUM_PROJECTS_DIR", YUM_WORKSPACE_ROOT / "Project")
YUM_YOUTUBE_DIR = _get_path("YUM_YOUTUBE_DIR", YUM_WORKSPACE_ROOT / "Youtube")

_DEFAULT_OBSIDIAN_VAULT = Path.home() / "Desktop" / "Obsidian Vault"
OBSIDIAN_VAULT_PATH = _get_path(
    "OBSIDIAN_VAULT_PATH",
    _DEFAULT_OBSIDIAN_VAULT if (_DEFAULT_OBSIDIAN_VAULT / ".obsidian").is_dir() else Path(""),
)
if str(OBSIDIAN_VAULT_PATH) == str(PROJECT_ROOT):
    # Empty default resolved to PROJECT_ROOT; treat as unconfigured unless explicitly set
    if not os.getenv("OBSIDIAN_VAULT_PATH"):
        OBSIDIAN_VAULT_PATH = None
OBSIDIAN_INBOX_DIR = os.getenv("OBSIDIAN_INBOX_DIR", "00 Inbox").strip() or "00 Inbox"
OBSIDIAN_DAILY_DIR = os.getenv("OBSIDIAN_DAILY_DIR", "01 Daily").strip() or "01 Daily"

PROJECTS = {
    "yum project": PROJECT_ROOT,
}

CLOSEABLE_PROCESSES = {
    "notepad": {"notepad.exe"},
    "calculator": {"calculatorapp.exe", "calc.exe"},
    "chrome": {"chrome.exe"},
    "vs code": {"code.exe"},
    "brave": {"brave.exe"},
    "telegram": {"telegram.exe"},
}

# ============================================================
# DIRECTORY CREATION
# ============================================================

BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
BROWSER_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
TODOS_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)