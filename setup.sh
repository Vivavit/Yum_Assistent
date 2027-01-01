#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

APP_VERSION="1.0.0"
if [[ -f "VERSION" ]]; then
  APP_VERSION="$(tr -d '\r\n' < VERSION)"
fi

NON_INTERACTIVE=0
WITH_TTS=0
NO_LAUNCH=0

show_help() {
  cat <<EOF
Usage: ./setup.sh [--non-interactive] [--with-tts] [--no-launch]

  --non-interactive  Run without interactive prompts
  --with-tts         Automatically download Kokoro local TTS models (~354 MB)
  --no-launch        Do not prompt to launch Yum after setup completes
  -h, --help         Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --non-interactive) NON_INTERACTIVE=1 ;;
    --with-tts)        WITH_TTS=1 ;;
    --no-launch)       NO_LAUNCH=1 ;;
    -h|--help)         show_help; exit 0 ;;
    *)
      echo "[WARN] Unknown option: $1"
      ;;
  esac
  shift
done

echo "============================================================"
echo "  Yum AI Companion v${APP_VERSION} — Linux First-Time Setup"
echo "============================================================"
echo

# ------------------------------------------------------------
# [1/8] Check Python 3.10+
# ------------------------------------------------------------
echo "[1/8] Checking Python 3.10+..."
if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 was not found on your PATH."
  echo "        Install Python 3.10+ using your package manager:"
  echo "          Ubuntu/Debian: sudo apt install python3 python3-venv python3-pip"
  echo "          Fedora:        sudo dnf install python3 python3-pip"
  echo "          Arch:          sudo pacman -S python python-pip"
  exit 1
fi

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "[ERROR] Python 3.10+ is required, but found: $(python3 --version 2>&1)"
  exit 1
fi
echo "       [OK] Found $(python3 --version 2>&1)"

# ------------------------------------------------------------
# [2/8] Check Node.js 18+ (required when packaged binary absent)
# ------------------------------------------------------------
echo "[2/8] Checking desktop runtime..."
HAS_NPM=0
if command -v npm >/dev/null 2>&1; then
  HAS_NPM=1
fi

HAS_PACKAGED=0
if [[ -x "desktop/dist/linux-unpacked/yum" || -x "desktop/dist/linux-unpacked/Yum" ]] || compgen -G "desktop/dist/*.AppImage" >/dev/null 2>&1; then
  HAS_PACKAGED=1
fi

if [[ "$HAS_PACKAGED" -eq 1 ]]; then
  echo "       [OK] Packaged Linux desktop binary detected in desktop/dist/."
else
  if ! command -v node >/dev/null 2>&1; then
    echo "[ERROR] Node.js 18+ is required to run the Desktop App from source."
    echo "        Install Node.js LTS from https://nodejs.org/ or via nvm/your package manager."
    exit 1
  fi
  if ! node -e 'process.exit(parseInt(process.versions.node.split(".")[0], 10) >= 18 ? 0 : 1)'; then
    echo "[ERROR] Node.js 18+ is required, but found: $(node --version 2>&1)"
    exit 1
  fi
  echo "       [OK] Found Node.js $(node --version 2>&1)"
fi

# ------------------------------------------------------------
# [3/8] Check Linux system libraries & optional desktop helpers
# ------------------------------------------------------------
echo "[3/8] Checking Linux audio libraries & desktop helper tools..."
MISSING_SYS=()

if command -v ldconfig >/dev/null 2>&1; then
  if ! ldconfig -p 2>/dev/null | grep -qi "libportaudio"; then
    MISSING_SYS+=("libportaudio (portaudio19-dev / portaudio)")
  fi
fi

command -v xdotool   >/dev/null 2>&1 || MISSING_SYS+=("xdotool")
command -v playerctl >/dev/null 2>&1 || MISSING_SYS+=("playerctl")
if ! command -v xclip >/dev/null 2>&1 && ! command -v wl-copy >/dev/null 2>&1; then
  MISSING_SYS+=("xclip or wl-clipboard")
fi
if ! command -v wpctl >/dev/null 2>&1 && ! command -v pactl >/dev/null 2>&1; then
  MISSING_SYS+=("wpctl (wireplumber) or pactl (pulseaudio-utils)")
fi

if [[ ${#MISSING_SYS[@]} -eq 0 ]]; then
  echo "       [OK] All recommended Linux audio & desktop helper tools found."
else
  echo "       [WARN] Optional Linux libraries/tools missing: ${MISSING_SYS[*]}"
  echo "              Install for full audio/hotkey/clipboard/media support:"
  echo "              Ubuntu/Debian: sudo apt install portaudio19-dev xdotool playerctl xclip wl-clipboard pulseaudio-utils"
  echo "              Fedora:        sudo dnf install portaudio-devel xdotool playerctl xclip wl-clipboard pulseaudio-utils"
  echo "              Arch:          sudo pacman -S portaudio xdotool playerctl xclip wl-clipboard wireplumber"
fi

# ------------------------------------------------------------
# [4/8] Create Python virtual environment (.venv)
# ------------------------------------------------------------
echo "[4/8] Setting up Python virtual environment (.venv)..."
if [[ ! -x ".venv/bin/python" ]]; then
  python3 -m venv .venv
  echo "       [OK] Created .venv"
else
  echo "       [OK] Existing .venv found."
fi

VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"

# ------------------------------------------------------------
# [5/8] Upgrade pip and install Python requirements
# ------------------------------------------------------------
echo "[5/8] Upgrading pip and installing Python dependencies..."
"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -r requirements.txt
echo "       [OK] Python dependencies installed."

# ------------------------------------------------------------
# [6/8] Install Playwright Chromium browser
# ------------------------------------------------------------
echo "[6/8] Installing Playwright Chromium browser..."
"$VENV_PYTHON" -m playwright install chromium
echo "       [OK] Playwright Chromium ready."

# ------------------------------------------------------------
# [7/8] Install Desktop App (Electron) dependencies
# ------------------------------------------------------------
echo "[7/8] Checking Desktop App dependencies..."
if [[ -d "desktop/node_modules" ]]; then
  echo "       [OK] desktop/node_modules already installed."
elif [[ "$HAS_NPM" -eq 1 ]]; then
  echo "       Running npm install in desktop/..."
  (cd desktop && npm install)
  echo "       [OK] Desktop dependencies installed."
else
  echo "       [WARN] npm not found; skipping desktop/node_modules install."
fi

# ------------------------------------------------------------
# [8/8] Initialize .env configuration (never overwrite existing)
# ------------------------------------------------------------
echo "[8/8] Checking configuration file (.env)..."
if [[ -f ".env" ]]; then
  echo "       [OK] Existing .env preserved (not overwritten)."
elif [[ -f ".env.example" ]]; then
  cp ".env.example" ".env"
  echo "       [OK] Created .env from .env.example."
else
  echo "       [WARN] .env.example not found; Setup Wizard will create .env on first run."
fi

if [[ -f "$SCRIPT_DIR/launch_desktop.sh" ]]; then
  chmod +x "$SCRIPT_DIR/launch_desktop.sh" || true
fi

# ------------------------------------------------------------
# Optional: Download Kokoro local TTS models (~354 MB)
# ------------------------------------------------------------
echo
DO_TTS=0
if [[ "$WITH_TTS" -eq 1 ]]; then
  DO_TTS=1
elif [[ "$NON_INTERACTIVE" -eq 0 ]]; then
  read -r -p "Download Kokoro local offline TTS models (~354 MB)? [y/N]: " TTS_CHOICE || TTS_CHOICE=""
  case "${TTS_CHOICE,,}" in
    y|yes) DO_TTS=1 ;;
  esac
fi

if [[ "$DO_TTS" -eq 1 ]]; then
  echo "Downloading Kokoro local TTS models..."
  if "$VENV_PYTHON" scripts/setup_models.py; then
    echo "[OK] Kokoro TTS models downloaded."
  else
    echo "[WARN] Kokoro model download failed. You can retry later via:"
    echo "       .venv/bin/python scripts/setup_models.py"
    echo "       or inside the Setup Wizard."
  fi
else
  echo "[INFO] Skipped Kokoro TTS download (you can download it later in the Setup Wizard)."
fi

echo
echo "============================================================"
echo "  Setup complete! Yum AI Companion v${APP_VERSION} is ready."
echo "============================================================"
echo

if [[ "$NON_INTERACTIVE" -eq 0 && "$NO_LAUNCH" -eq 0 ]]; then
  read -r -p "Launch Yum AI Companion now? (Opens Setup Wizard on first run) [Y/n]: " LAUNCH_CHOICE || LAUNCH_CHOICE=""
  case "${LAUNCH_CHOICE,,}" in
    n|no) ;;
    *)
      exec "$SCRIPT_DIR/launch_desktop.sh"
      ;;
  esac
fi
