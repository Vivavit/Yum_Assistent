"""
Single source of truth for Yum AI Companion version and release metadata.
"""

from pathlib import Path
from typing import Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent
VERSION_FILE = PROJECT_ROOT / "VERSION"

APP_NAME = "Yum AI Companion"
BUILD_CHANNEL = "stable"
APP_DESCRIPTION = (
    "Local-first AI desktop companion with Dynamic Island HUD, real-time voice, "
    "screen vision, semantic memory, and safe system automation."
)


def read_version(version_file: Optional[Path] = None) -> str:
    """Read the semantic version string from VERSION, falling back to '1.0.0'."""
    target = Path(version_file) if version_file is not None else VERSION_FILE
    try:
        raw = target.read_text(encoding="utf-8").strip()
        if raw:
            # Use first non-empty line to avoid stray trailing comments/lines
            for line in raw.splitlines():
                cleaned = line.strip()
                if cleaned:
                    return cleaned
    except OSError:
        pass
    return "1.0.0"


APP_VERSION = read_version()


def get_version_info() -> Dict[str, str]:
    """Return structured application version and release metadata."""
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "channel": BUILD_CHANNEL,
        "description": APP_DESCRIPTION,
    }
