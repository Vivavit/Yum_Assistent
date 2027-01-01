#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

APP_VERSION="1.0.0"
if [[ -f "VERSION" ]]; then
  APP_VERSION="$(tr -d '\r\n' < VERSION)"
fi

LAUNCH_MODE="dev"
WIZARD_FLAG=""

show_help() {
  cat <<EOF
Yum AI Companion v${APP_VERSION} Launcher (Linux)

Usage: ./launch_desktop.sh [--dev | --prod] [--wizard]

  --dev      Start Python engine + Electron app from source (default)
  --prod     Launch packaged AppImage or desktop/dist/linux-unpacked binary
  --wizard   Open the First-Run Setup Wizard on launch
  -h, --help Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --prod)    LAUNCH_MODE="prod" ;;
    --dev)     LAUNCH_MODE="dev" ;;
    --wizard)  WIZARD_FLAG="--wizard" ;;
    -h|--help) show_help; exit 0 ;;
    *)
      echo "[WARN] Unknown option: $1"
      ;;
  esac
  shift
done

echo "============================================================"
echo "  Yum AI Companion v${APP_VERSION} (Dynamic Island — Linux)"
echo "============================================================"
echo

if [[ "$LAUNCH_MODE" == "prod" ]]; then
  PROD_BIN=""
  shopt -s nullglob
  APPIMAGES=(desktop/dist/*.AppImage)
  shopt -u nullglob
  if [[ ${#APPIMAGES[@]} -gt 0 ]]; then
    PROD_BIN="${APPIMAGES[0]}"
  elif [[ -x "desktop/dist/linux-unpacked/yum" ]]; then
    PROD_BIN="desktop/dist/linux-unpacked/yum"
  elif [[ -x "desktop/dist/linux-unpacked/Yum" ]]; then
    PROD_BIN="desktop/dist/linux-unpacked/Yum"
  fi

  if [[ -n "$PROD_BIN" ]]; then
    echo "Launching packaged Yum AI Companion v${APP_VERSION} ($PROD_BIN)..."
    if [[ -n "$WIZARD_FLAG" ]]; then
      exec "$PROD_BIN" "$WIZARD_FLAG"
    else
      exec "$PROD_BIN"
    fi
  else
    echo "[WARN] Packaged Linux binary not found in desktop/dist/."
    echo "       Build it first with: cd desktop && npm run build:linux"
    echo "       Falling back to development mode..."
    echo
  fi
fi

PYTHON_EXE=""
if [[ -x "$SCRIPT_DIR/.venv/bin/python" ]]; then
  PYTHON_EXE="$SCRIPT_DIR/.venv/bin/python"
elif [[ -x "$SCRIPT_DIR/venv/bin/python" ]]; then
  PYTHON_EXE="$SCRIPT_DIR/venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  echo "[WARN] .venv not found; using system python3. Run ./setup.sh for an isolated environment."
  PYTHON_EXE="$(command -v python3)"
else
  echo "[ERROR] Python virtual environment (.venv) and python3 were not found."
  echo "        Please run ./setup.sh first."
  exit 1
fi

ENGINE_PID=""
cleanup() {
  if [[ -n "$ENGINE_PID" ]] && kill -0 "$ENGINE_PID" 2>/dev/null; then
    echo "Stopping Python AI Engine (PID $ENGINE_PID)..."
    kill "$ENGINE_PID" 2>/dev/null || true
    wait "$ENGINE_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "[1/2] Starting Python AI Engine & WebSocket Bridge..."
"$PYTHON_EXE" yum_assistant.py &
ENGINE_PID=$!

echo "[2/2] Waiting for engine bridge to initialize..."
sleep 3

echo "Starting Dynamic Island Desktop App..."
if [[ -n "$WIZARD_FLAG" ]]; then
  echo "       Opening First-Run Setup Wizard..."
  (cd desktop && npm start -- "$WIZARD_FLAG")
else
  (cd desktop && npm start)
fi

echo
echo "Desktop application closed."
