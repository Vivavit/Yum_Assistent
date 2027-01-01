"""
Environment diagnostics, safe .env configuration manager, provider tester,
and Kokoro TTS model downloader for Yum AI Companion.

Usable both as an importable Python module and as a JSON CLI invoked by the
Electron Setup Wizard:
    python setup_manager.py --check --json
    python setup_manager.py --get-config --json
    python setup_manager.py --save-config       (reads JSON from stdin)
    python setup_manager.py --test-provider     (reads JSON from stdin)
    python setup_manager.py --download-tts      (streams NDJSON progress)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from version import APP_NAME, APP_VERSION, BUILD_CHANNEL

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_ENV_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"
TTS_DIR = PROJECT_ROOT / "tts"

CORE_PACKAGES: List[str] = [
    "websockets",
    "numpy",
    "psutil",
    "requests",
    "sounddevice",
    "soundfile",
    "faster_whisper",
    "kokoro_onnx",
    "google.genai",
    "dotenv",
    "playwright",
    "openwakeword",
    "onnxruntime",
]

WINDOWS_ONLY_PACKAGES = frozenset({"pycaw"})

LINUX_HELPER_TOOLS: Tuple[str, ...] = (
    "xdotool",
    "playerctl",
    "wpctl",
    "pactl",
    "xclip",
    "wl-copy",
)

TTS_ASSETS: List[Tuple[str, str]] = [
    (
        "kokoro-v1.0.onnx",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx",
    ),
    (
        "voices-v1.0.bin",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin",
    ),
]

# Built-in fallback defaults matching config.py / .env.example
DEFAULT_CONFIG_VALUES: Dict[str, str] = {
    "USER_NAME": "",
    "LLM_PROVIDER": "ollama",
    "GEMINI_API_KEY": "",
    "GEMINI_MODEL": "gemini-3.5-flash-lite",
    "GEMINI_LIVE_MODEL": "gemini-4-live",
    "OLLAMA_URL": "http://127.0.0.1:11434/api/chat",
    "OLLAMA_MODEL": "qwen3.5:9b",
    "OLLAMA_VISION_MODEL": "qwen3-vl:8b",
    "OLLAMA_EMBED_MODEL": "nomic-embed-text:latest",
    "TTS_PROVIDER": "kokoro",
    "GEMINI_TTS_VOICE": "Aoede",
    "KOKORO_VOICE": "bf_alice",
    "EDGE_TTS_VOICE": "en-US-AriaNeural",
    "WHISPER_MODEL_SIZE": "small.en",
    "WHISPER_DEVICE": "",
    "MIC_ENABLED": "true",
    "INPUT_DEVICE_NAME_HINT": "",
    "OWW_ENABLED": "true",
    "MEMORY_ENABLED": "true",
    "SETUP_COMPLETED": "false",
}

BOOL_CONFIG_KEYS = frozenset({
    "MIC_ENABLED",
    "OWW_ENABLED",
    "MEMORY_ENABLED",
    "SETUP_COMPLETED",
    "WHISPER_FALLBACK_ENABLED",
    "BROWSER_HEADLESS",
    "BROWSER_AUTO_DISMISS_OVERLAYS",
    "HOTKEY_ENABLED",
})

# Keys returned in --get-config (excluding raw GEMINI_API_KEY, which is masked)
PUBLIC_CONFIG_KEYS: Tuple[str, ...] = (
    "USER_NAME",
    "LLM_PROVIDER",
    "GEMINI_MODEL",
    "GEMINI_LIVE_MODEL",
    "OLLAMA_URL",
    "OLLAMA_MODEL",
    "OLLAMA_VISION_MODEL",
    "OLLAMA_EMBED_MODEL",
    "TTS_PROVIDER",
    "GEMINI_TTS_VOICE",
    "KOKORO_VOICE",
    "EDGE_TTS_VOICE",
    "WHISPER_MODEL_SIZE",
    "WHISPER_DEVICE",
    "MIC_ENABLED",
    "INPUT_DEVICE_NAME_HINT",
    "OWW_ENABLED",
    "MEMORY_ENABLED",
    "SETUP_COMPLETED",
)

# Allowlist of valid .env keys accepted by save_env_config
ALLOWED_ENV_KEYS = frozenset({
    "SETUP_COMPLETED",
    "USER_NAME",
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GEMINI_LIVE_MODEL",
    "GEMINI_BASE_URL",
    "GEMINI_TTS_MODEL",
    "GEMINI_TTS_VOICE",
    "OLLAMA_URL",
    "OLLAMA_EMBED_URL",
    "OLLAMA_MODEL",
    "OLLAMA_FAST_MODEL",
    "OLLAMA_BRAIN_MODEL",
    "OLLAMA_VISION_MODEL",
    "OLLAMA_EMBED_MODEL",
    "OLLAMA_KEEP_ALIVE",
    "STUDY_IDLE_MINUTES",
    "WHISPER_MODEL_SIZE",
    "WHISPER_DEVICE",
    "WHISPER_COMPUTE_TYPE",
    "WHISPER_FALLBACK_ENABLED",
    "TTS_PROVIDER",
    "EDGE_TTS_VOICE",
    "KOKORO_MODEL",
    "KOKORO_VOICES",
    "KOKORO_VOICE",
    "KOKORO_SPEED",
    "MIC_ENABLED",
    "INPUT_DEVICE_NAME_HINT",
    "EXCLUDED_INPUT_DEVICE_HINTS",
    "AUDIO_INPUT_GAIN",
    "MAX_TOOL_ROUNDS",
    "CONFIRMATION_TIMEOUT_SECONDS",
    "BROWSER_CONFIRMATION_TIMEOUT_SECONDS",
    "VISION_REQUEST_TIMEOUT_SECONDS",
    "MAX_HISTORY_MESSAGES",
    "MAX_TOOL_RESULT_CHARS",
    "BROWSER_PROFILE_DIR",
    "BROWSER_DOWNLOAD_DIR",
    "BROWSER_HEADLESS",
    "BROWSER_DEFAULT",
    "BROWSER_NAVIGATION_TIMEOUT",
    "BROWSER_MAX_TEXT",
    "BROWSER_MAX_WAIT_SECONDS",
    "BROWSER_MAX_TABS",
    "BROWSER_DOWNLOAD_TIMEOUT",
    "BROWSER_AUTO_DISMISS_OVERLAYS",
    "OWW_ENABLED",
    "OWW_THRESHOLD",
    "OWW_INPUT_GAIN",
    "OWW_MODEL_PATH",
    "OWW_INFERENCE_FRAMEWORK",
    "WAKE_WORD_ACKNOWLEDGMENT",
    "HOTKEY_ENABLED",
    "HOTKEY_COMBINATION",
    "VAD_SILENCE_DURATION",
    "VAD_INITIAL_TIMEOUT",
    "VAD_MAX_DURATION",
    "VAD_MIN_THRESHOLD",
    "MEMORY_ENABLED",
    "MEMORY_DB_PATH",
    "MAX_CONTEXT_FACTS",
    "SUMMARY_INTERVAL",
    "TODOS_FILE_PATH",
    "AUDIT_LOG_PATH",
    "YUM_WORKSPACE_ROOT",
    "YUM_PROJECTS_DIR",
    "YUM_YOUTUBE_DIR",
})

# Synthetic/meta keys that callers may include in a save payload
META_PAYLOAD_KEYS = frozenset({
    "GEMINI_API_KEY_SET",
    "GEMINI_API_KEY_MASKED",
    "CLEAR_GEMINI_API_KEY",
})

_ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def mask_secret(secret: Optional[str]) -> str:
    """Return a safely masked representation of a secret, never the raw value."""
    val = (secret or "").strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "•" * max(4, len(val))
    return f"{val[:4]}••••••{val[-4:]}"


def _redact_secret(text: str, secret: Optional[str]) -> str:
    """Strip any accidental occurrences of a raw secret from error messages."""
    if not secret:
        return text
    s = secret.strip()
    if not s:
        return text
    return text.replace(s, "[REDACTED]")


def _unquote_env_value(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    return val


def parse_env_file(path: Path) -> Dict[str, str]:
    """Parse a .env file into a dict of KEY -> value without mutating os.environ."""
    result: Dict[str, str] = {}
    if not path.is_file():
        return result
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_LINE_RE.match(line)
        if not match:
            continue
        key, raw_val = match.group(1), match.group(2)
        result[key] = _unquote_env_value(raw_val)
    return result


def is_setup_needed(env_path: Optional[Path] = None) -> bool:
    """
    Determine whether the First-Run Setup Wizard should be launched.

    Returns True if:
    - `.env` does not exist, OR
    - `SETUP_COMPLETED` is not truthy AND neither `GEMINI_API_KEY` nor `USER_NAME`
      is configured in `.env`.
    """
    target = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    if not target.is_file():
        return True
    env_vals = parse_env_file(target)
    if _parse_bool(env_vals.get("SETUP_COMPLETED"), False):
        return False
    has_gemini_key = bool(env_vals.get("GEMINI_API_KEY", "").strip())
    has_user_name = bool(env_vals.get("USER_NAME", "").strip())
    return not (has_gemini_key or has_user_name)


def read_env_config(
    env_path: Optional[Path] = None,
    example_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Read current configuration from `.env` (falling back to `.env.example` and
    built-in defaults). NEVER includes raw `GEMINI_API_KEY`.
    """
    target_env = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    target_example = Path(example_path) if example_path is not None else DEFAULT_ENV_EXAMPLE_PATH

    env_exists = target_env.is_file()
    merged: Dict[str, str] = dict(DEFAULT_CONFIG_VALUES)
    if target_example.is_file():
        for k, v in parse_env_file(target_example).items():
            if k != "GEMINI_API_KEY":
                merged[k] = v
    env_vals = parse_env_file(target_env) if env_exists else {}
    merged.update(env_vals)

    raw_api_key = env_vals.get("GEMINI_API_KEY", "").strip()
    setup_completed = _parse_bool(env_vals.get("SETUP_COMPLETED"), False)
    setup_needed = is_setup_needed(target_env)

    config_out: Dict[str, Any] = {}
    for key in PUBLIC_CONFIG_KEYS:
        if key in BOOL_CONFIG_KEYS:
            default_bool = _parse_bool(DEFAULT_CONFIG_VALUES.get(key), False)
            config_out[key] = _parse_bool(merged.get(key), default_bool)
        else:
            config_out[key] = str(merged.get(key, DEFAULT_CONFIG_VALUES.get(key, ""))).strip()

    # Keep exact schema ordering & masked secret fields
    ordered_config: Dict[str, Any] = {
        "USER_NAME": config_out["USER_NAME"],
        "LLM_PROVIDER": config_out["LLM_PROVIDER"],
        "GEMINI_API_KEY_SET": bool(raw_api_key),
        "GEMINI_API_KEY_MASKED": mask_secret(raw_api_key),
        "GEMINI_MODEL": config_out["GEMINI_MODEL"],
        "GEMINI_LIVE_MODEL": config_out["GEMINI_LIVE_MODEL"],
        "OLLAMA_URL": config_out["OLLAMA_URL"],
        "OLLAMA_MODEL": config_out["OLLAMA_MODEL"],
        "OLLAMA_VISION_MODEL": config_out["OLLAMA_VISION_MODEL"],
        "OLLAMA_EMBED_MODEL": config_out["OLLAMA_EMBED_MODEL"],
        "TTS_PROVIDER": config_out["TTS_PROVIDER"],
        "GEMINI_TTS_VOICE": config_out["GEMINI_TTS_VOICE"],
        "KOKORO_VOICE": config_out["KOKORO_VOICE"],
        "EDGE_TTS_VOICE": config_out["EDGE_TTS_VOICE"],
        "WHISPER_MODEL_SIZE": config_out["WHISPER_MODEL_SIZE"],
        "WHISPER_DEVICE": config_out["WHISPER_DEVICE"],
        "MIC_ENABLED": config_out["MIC_ENABLED"],
        "INPUT_DEVICE_NAME_HINT": config_out["INPUT_DEVICE_NAME_HINT"],
        "OWW_ENABLED": config_out["OWW_ENABLED"],
        "MEMORY_ENABLED": config_out["MEMORY_ENABLED"],
        "SETUP_COMPLETED": setup_completed,
    }

    return {
        "env_exists": env_exists,
        "setup_completed": setup_completed,
        "setup_needed": setup_needed,
        "config": ordered_config,
    }


def _validate_and_format_value(key: str, value: Any) -> str:
    """Validate an env value against injection/control characters and stringify it."""
    if value is None:
        return ""
    if key in BOOL_CONFIG_KEYS:
        if isinstance(value, bool):
            return "true" if value else "false"
        text = str(value).strip()
        if _CONTROL_CHAR_RE.search(text):
            raise ValueError(f"Invalid control character in value for {key}")
        return "true" if _parse_bool(text, False) else "false"

    text = str(value).strip()
    if _CONTROL_CHAR_RE.search(text):
        raise ValueError(f"Invalid control character in value for {key}")
    return text


def save_env_config(
    payload: Dict[str, Any],
    env_path: Optional[Path] = None,
    example_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Validate and atomically merge configuration updates into `.env`.

    - Rejects unknown keys (outside ALLOWED_ENV_KEYS) and control characters / newlines.
    - Preserves comments, blank lines, and any existing keys not in payload.
    - Preserves existing GEMINI_API_KEY when omitted, empty, or containing `•`,
      unless `CLEAR_GEMINI_API_KEY` is truthy.
    - Sets `SETUP_COMPLETED=true` by default unless explicitly supplied.
    """
    if not isinstance(payload, dict):
        raise ValueError("Configuration payload must be a JSON object.")

    target_env = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    target_example = Path(example_path) if example_path is not None else DEFAULT_ENV_EXAMPLE_PATH

    clear_api_key = _parse_bool(payload.get("CLEAR_GEMINI_API_KEY"), False)
    updates: Dict[str, str] = {}

    for raw_key, raw_val in payload.items():
        if not isinstance(raw_key, str):
            raise ValueError("Configuration keys must be strings.")
        key = raw_key.strip()
        if _CONTROL_CHAR_RE.search(key):
            raise ValueError("Invalid control character in configuration key.")
        if key in META_PAYLOAD_KEYS:
            continue
        if key not in ALLOWED_ENV_KEYS:
            raise ValueError(f"Unsupported configuration key: {key}")

        if key == "GEMINI_API_KEY":
            if clear_api_key:
                continue
            cleaned_key = _validate_and_format_value(key, raw_val)
            # Keep existing key if empty or masked
            if not cleaned_key or "•" in cleaned_key:
                continue
            updates[key] = cleaned_key
        else:
            updates[key] = _validate_and_format_value(key, raw_val)

    if clear_api_key:
        updates["GEMINI_API_KEY"] = ""

    if "SETUP_COMPLETED" not in updates:
        updates["SETUP_COMPLETED"] = "true"

    # Load existing .env lines (or seed from .env.example for a fresh install)
    if target_env.is_file():
        existing_lines = target_env.read_text(encoding="utf-8", errors="replace").splitlines()
    elif target_example.is_file():
        existing_lines = target_example.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        existing_lines = []

    updated_keys: set[str] = set()
    new_lines: List[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            match = _ENV_LINE_RE.match(line)
            if match:
                key = match.group(1)
                if key in updates:
                    if key not in updated_keys:
                        new_lines.append(f"{key}={updates[key]}")
                        updated_keys.add(key)
                    # Skip duplicate occurrences of the same updated key
                    continue
        new_lines.append(line)

    # Append any updated keys that did not already exist in the file
    remaining = [k for k in updates if k not in updated_keys]
    if remaining:
        if new_lines and new_lines[-1].strip() != "":
            new_lines.append("")
        for key in remaining:
            new_lines.append(f"{key}={updates[key]}")

    content = "\n".join(new_lines) + "\n"

    target_env.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(target_env.parent),
            prefix=".env.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            tmp_file.write(content)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target_env)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise

    return {"ok": True, "env_path": str(target_env)}


def _ollama_base_url(ollama_url: Optional[str]) -> str:
    raw = (ollama_url or "").strip() or "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = f"http://{raw}"
    parsed = urllib.parse.urlsplit(raw)
    scheme = parsed.scheme if parsed.scheme in ("http", "https") else "http"
    netloc = parsed.netloc or "127.0.0.1:11434"
    return f"{scheme}://{netloc}"


def _probe_ollama(ollama_url: Optional[str], timeout: float = 2.0) -> Dict[str, Any]:
    base_url = _ollama_base_url(ollama_url)
    tags_url = f"{base_url}/api/tags"
    req = urllib.request.Request(tags_url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            data = json.loads(body) if body else {}
            models = [
                str(m.get("name"))
                for m in (data.get("models") or [])
                if isinstance(m, dict) and m.get("name")
            ]
            return {"reachable": True, "url": base_url, "models": models}
    except Exception:
        return {"reachable": False, "url": base_url, "models": []}


def _get_os_name(plat: Optional[str] = None) -> str:
    p = (plat if plat is not None else sys.platform).lower()
    if p == "win32":
        return "Windows"
    if p.startswith("linux"):
        return "Linux"
    if p == "darwin":
        return "macOS"
    return platform.system() or p


def _find_python(project_root: Optional[Path] = None) -> str:
    """Return the preferred Python executable, checking platform-appropriate venv paths."""
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    if sys.platform == "win32":
        candidates = [
            root / ".venv" / "Scripts" / "python.exe",
            root / "venv" / "Scripts" / "python.exe",
        ]
    else:
        candidates = [
            root / ".venv" / "bin" / "python",
            root / ".venv" / "bin" / "python3",
            root / "venv" / "bin" / "python",
            root / "venv" / "bin" / "python3",
        ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _get_required_packages() -> List[str]:
    """Return core packages required on the current platform (never requiring Windows-only pycaw on Linux)."""
    if sys.platform == "win32":
        return list(CORE_PACKAGES)
    return [pkg for pkg in CORE_PACKAGES if pkg not in WINDOWS_ONLY_PACKAGES]


def _check_packages() -> Dict[str, Any]:
    installed: List[str] = []
    missing: List[str] = []
    for pkg in _get_required_packages():
        found = False
        try:
            spec = importlib.util.find_spec(pkg)
            found = spec is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            found = False
        if found:
            installed.append(pkg)
        else:
            missing.append(pkg)
    return {
        "ok": len(missing) == 0,
        "missing": missing,
        "installed": installed,
    }


def _check_linux_tools() -> Dict[str, bool]:
    """Detect optional Linux desktop helper binaries via PATH."""
    return {tool: bool(shutil.which(tool)) for tool in LINUX_HELPER_TOOLS}


def _check_hardware() -> Dict[str, Any]:
    cuda_available = False
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            cuda_available = True
    except Exception:
        pass
    if not cuda_available:
        try:
            import torch

            if torch.cuda.is_available():
                cuda_available = True
        except Exception:
            pass
    return {
        "cuda_available": cuda_available,
        "whisper_recommended_device": "cuda" if cuda_available else "cpu",
        "whisper_recommended_model": "distil-large-v3.5" if cuda_available else "small.en",
    }


def _resolve_project_path(raw: Optional[str], default: Path) -> Path:
    if not raw or not raw.strip():
        return default
    p = Path(raw.strip()).expanduser()
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p.resolve()


def _check_tts_models(env_vals: Dict[str, str]) -> Dict[str, Any]:
    model_path = _resolve_project_path(
        env_vals.get("KOKORO_MODEL"), TTS_DIR / "kokoro-v1.0.onnx"
    )
    voices_path = _resolve_project_path(
        env_vals.get("KOKORO_VOICES"), TTS_DIR / "voices-v1.0.bin"
    )

    model_size = model_path.stat().st_size if model_path.is_file() else 0
    voices_size = voices_path.stat().st_size if voices_path.is_file() else 0
    model_exists = model_size > 0
    voices_exists = voices_size > 0
    total_mb = round((model_size + voices_size) / (1024 * 1024), 1)
    return {
        "kokoro_ready": model_exists and voices_exists,
        "model_exists": model_exists,
        "voices_exists": voices_exists,
        "total_mb": total_mb,
    }


def _check_audio_devices() -> Dict[str, Any]:
    input_devices: List[Dict[str, Any]] = []
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                raw_name = str(dev.get("name", f"Microphone {idx}"))
                clean_name = " ".join(raw_name.split())
                input_devices.append({
                    "index": int(idx),
                    "name": clean_name,
                })
    except Exception:
        input_devices = []
    return {
        "ok": len(input_devices) > 0,
        "input_devices": input_devices,
    }


def _check_tesseract() -> Dict[str, Any]:
    candidates: List[Optional[str]] = [shutil.which("tesseract")]
    if sys.platform == "win32":
        candidates.extend([
            shutil.which("tesseract.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Tesseract-OCR", "tesseract.exe"),
            os.path.join(
                os.environ.get("LOCALAPPDATA", ""),
                "Programs",
                "Tesseract-OCR",
                "tesseract.exe",
            ),
        ])
    found = any(p and os.path.isfile(p) for p in candidates)
    return {"tesseract_available": found}


def _check_wake_word(env_vals: Dict[str, str]) -> Dict[str, Any]:
    default_model = PROJECT_ROOT / "models" / "wake_word" / "yum.onnx"
    model_path = _resolve_project_path(env_vals.get("OWW_MODEL_PATH"), default_model)
    return {
        "custom_model_exists": model_path.is_file(),
        "path": str(model_path),
    }


def run_diagnostics(env_path: Optional[Path] = None) -> Dict[str, Any]:
    """Run full environment diagnostics for Yum AI Companion."""
    target_env = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    env_exists = target_env.is_file()
    env_vals = parse_env_file(target_env) if env_exists else {}

    py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 10)

    ollama_url = env_vals.get("OLLAMA_URL") or DEFAULT_CONFIG_VALUES["OLLAMA_URL"]

    return {
        "app": {
            "name": APP_NAME,
            "version": APP_VERSION,
            "channel": BUILD_CHANNEL,
        },
        "platform": sys.platform,
        "os_name": _get_os_name(sys.platform),
        "setup_needed": is_setup_needed(target_env),
        "env_exists": env_exists,
        "python": {
            "ok": py_ok,
            "version": py_version,
            "executable": _find_python(),
        },
        "packages": _check_packages(),
        "hardware": _check_hardware(),
        "ollama": _probe_ollama(ollama_url, timeout=2.0),
        "tts_models": _check_tts_models(env_vals),
        "audio": _check_audio_devices(),
        "ocr": _check_tesseract(),
        "wake_word": _check_wake_word(env_vals),
        "linux_tools": _check_linux_tools() if sys.platform.startswith("linux") else {},
    }


def test_provider(
    payload: Dict[str, Any],
    env_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Verify connectivity and credentials for 'ollama', 'gemini', or 'gemini_live'.
    Never puts API keys into URL query strings or returns raw keys in messages.
    """
    if not isinstance(payload, dict):
        return {
            "ok": False,
            "provider": "",
            "message": "Request payload must be a JSON object.",
            "models": [],
        }

    target_env = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    env_vals = parse_env_file(target_env) if target_env.is_file() else {}
    provider = str(payload.get("provider") or "").strip().lower()

    if provider == "ollama":
        url = str(payload.get("ollama_url") or env_vals.get("OLLAMA_URL") or "").strip()
        probe = _probe_ollama(url, timeout=5.0)
        if probe["reachable"]:
            count = len(probe["models"])
            return {
                "ok": True,
                "provider": "ollama",
                "message": f"Connected to Ollama at {probe['url']} ({count} model(s) found).",
                "models": probe["models"],
            }
        return {
            "ok": False,
            "provider": "ollama",
            "message": f"Could not reach Ollama at {probe['url']}. Make sure Ollama is running.",
            "models": [],
        }

    if provider in ("gemini", "gemini_live"):
        provided_key = str(payload.get("gemini_api_key") or "").strip()
        if not provided_key or "•" in provided_key:
            api_key = env_vals.get("GEMINI_API_KEY", "").strip()
        else:
            api_key = provided_key

        if not api_key:
            return {
                "ok": False,
                "provider": provider,
                "message": "No Gemini API key provided or saved in .env.",
                "models": [],
            }
        if _CONTROL_CHAR_RE.search(api_key):
            return {
                "ok": False,
                "provider": provider,
                "message": "Gemini API key contains invalid control characters.",
                "models": [],
            }

        endpoint = "https://generativelanguage.googleapis.com/v1beta/models"
        req = urllib.request.Request(
            endpoint,
            headers={
                "x-goog-api-key": api_key,
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                data = json.loads(body) if body else {}
                models: List[str] = []
                for item in data.get("models") or []:
                    if isinstance(item, dict) and item.get("name"):
                        name = str(item["name"])
                        if name.startswith("models/"):
                            name = name[len("models/"):]
                        models.append(name)
                return {
                    "ok": True,
                    "provider": provider,
                    "message": f"Gemini API key verified ({len(models)} models accessible).",
                    "models": models[:50],
                }
        except urllib.error.HTTPError as err:
            if err.code in (400, 401, 403):
                msg = "Invalid or unauthorized Gemini API key."
            elif err.code == 429:
                msg = "Gemini API rate limit reached (HTTP 429). Key appears valid."
            else:
                msg = f"Gemini API returned HTTP {err.code}."
            return {
                "ok": False,
                "provider": provider,
                "message": _redact_secret(msg, api_key),
                "models": [],
            }
        except Exception as err:
            safe_err = _redact_secret(str(err), api_key)
            return {
                "ok": False,
                "provider": provider,
                "message": f"Failed to reach Gemini API: {safe_err}",
                "models": [],
            }

    return {
        "ok": False,
        "provider": provider,
        "message": f"Unsupported provider: {provider or '(empty)'}",
        "models": [],
    }


def _default_emit(event: Dict[str, Any]) -> None:
    print(json.dumps(event), flush=True)


def download_tts_models(
    tts_dir: Optional[Path] = None,
    emit: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> bool:
    """
    Download Kokoro TTS assets into `tts/` while emitting newline-delimited
    JSON progress events.
    """
    target_dir = Path(tts_dir) if tts_dir is not None else TTS_DIR
    send = emit or _default_emit
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        import requests
    except ImportError:
        send({
            "event": "error",
            "file": "",
            "downloaded_mb": 0.0,
            "total_mb": 0.0,
            "percent": 0.0,
            "message": "Python 'requests' package is not installed.",
        })
        return False

    for filename, url in TTS_ASSETS:
        dest = target_dir / filename
        if dest.is_file() and dest.stat().st_size > 0:
            size_mb = round(dest.stat().st_size / (1024 * 1024), 2)
            send({
                "event": "skip",
                "file": filename,
                "downloaded_mb": size_mb,
                "total_mb": size_mb,
                "percent": 100.0,
                "message": f"{filename} already exists ({size_mb:.1f} MB).",
            })
            continue

        tmp_path = dest.with_suffix(dest.suffix + ".part")
        send({
            "event": "start",
            "file": filename,
            "downloaded_mb": 0.0,
            "total_mb": 0.0,
            "percent": 0.0,
            "message": f"Downloading {filename}...",
        })
        try:
            with requests.get(url, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                total_bytes = int(resp.headers.get("content-length", 0) or 0)
                total_mb = round(total_bytes / (1024 * 1024), 2) if total_bytes else 0.0
                downloaded = 0
                last_emit_time = 0.0
                last_emit_pct = -1.0

                with tmp_path.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=262144):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        dl_mb = round(downloaded / (1024 * 1024), 2)
                        pct = round((downloaded * 100.0 / total_bytes), 1) if total_bytes else 0.0
                        if (now - last_emit_time >= 0.25) or (pct - last_emit_pct >= 2.0):
                            last_emit_time = now
                            last_emit_pct = pct
                            send({
                                "event": "progress",
                                "file": filename,
                                "downloaded_mb": dl_mb,
                                "total_mb": total_mb,
                                "percent": pct,
                                "message": f"Downloading {filename} ({dl_mb:.1f} / {total_mb:.1f} MB)",
                            })

            tmp_path.replace(dest)
            final_mb = round(dest.stat().st_size / (1024 * 1024), 2)
            send({
                "event": "done",
                "file": filename,
                "downloaded_mb": final_mb,
                "total_mb": final_mb,
                "percent": 100.0,
                "message": f"Downloaded {filename} ({final_mb:.1f} MB).",
            })
        except Exception as err:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            send({
                "event": "error",
                "file": filename,
                "downloaded_mb": 0.0,
                "total_mb": 0.0,
                "percent": 0.0,
                "message": f"Failed to download {filename}: {err}",
            })
            return False

    return True


def _read_stdin_json() -> Dict[str, Any]:
    raw = sys.stdin.read().lstrip("\ufeff")
    if not raw or not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object on stdin.")
    return data


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Yum AI Companion setup diagnostics and configuration manager."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Run environment diagnostics.")
    mode.add_argument("--get-config", action="store_true", help="Read current .env configuration (secrets masked).")
    mode.add_argument("--save-config", action="store_true", help="Validate and save JSON config from stdin to .env.")
    mode.add_argument("--test-provider", action="store_true", help="Test AI provider connectivity from stdin JSON.")
    mode.add_argument("--download-tts", action="store_true", help="Download Kokoro TTS model assets with JSON progress.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    parser.add_argument("--env-path", type=str, default=None, help="Optional path to .env file.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    env_path = Path(args.env_path) if args.env_path else None

    if args.check:
        result = run_diagnostics(env_path=env_path)
        print(json.dumps(result))
        return 0

    if args.get_config:
        result = read_env_config(env_path=env_path)
        print(json.dumps(result))
        return 0

    if args.save_config:
        try:
            payload = _read_stdin_json()
            result = save_env_config(payload, env_path=env_path)
            print(json.dumps(result))
            return 0
        except Exception as err:
            print(json.dumps({"ok": False, "error": str(err)}))
            return 1

    if args.test_provider:
        try:
            payload = _read_stdin_json()
        except Exception as err:
            print(json.dumps({
                "ok": False,
                "provider": "",
                "message": f"Invalid JSON input: {err}",
                "models": [],
            }))
            return 1
        result = test_provider(payload, env_path=env_path)
        print(json.dumps(result))
        return 0

    if args.download_tts:
        ok = download_tts_models()
        return 0 if ok else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
