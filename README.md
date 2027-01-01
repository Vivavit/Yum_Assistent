<div align="center">

<img src="desktop/assets/icon.png" alt="Yum AI Companion logo" width="112" height="112" />

# Yum AI Companion

**Voice-first desktop AI companion with a floating Dynamic Island HUD for Windows & Linux.**

Run with ultra-low-latency **Gemini Live Cloud** voice, or **100% locally** with Ollama, Whisper, and Kokoro TTS.

<p>
  <a href="https://github.com/Vivavit/Yum_Assistent/actions/workflows/ci.yml"><img src="https://github.com/Vivavit/Yum_Assistent/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/version-v1.0.0-2563eb" alt="Version v1.0.0" />
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20%7C%20Linux-0078D6?logo=windows&logoColor=white" alt="Platform Windows 10/11 and Linux" />
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/electron-34-47848F?logo=electron&logoColor=white" alt="Electron 34" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-16a34a" alt="License MIT" /></a>
</p>

<p>
  <a href="#quick-start">Quick Start</a> ·
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#privacy--safety">Privacy &amp; Safety</a> ·
  <a href="#contributing">Contributing</a>
</p>

</div>

---

<!--
  DEMO MEDIA: Drop your GIF or screenshots into docs/assets/ and uncomment below.
  <p align="center">
    <img src="docs/assets/demo.gif" alt="Yum AI Companion Dynamic Island Demo" width="760" />
  </p>
-->

## Features

- **Floating Dynamic Island HUD (`desktop/`)** — Sleek, always-on-top monochrome overlay with an expressive animated avatar, live audio waveform visualizer, streaming captions, and an expandable drawer for chat, to-dos, memory, timers, and settings.
- **First-Run Setup Wizard** — Guided onboarding launched automatically via `setup.bat` (Windows) or `./setup.sh` (Linux) covering profile, system diagnostics, AI mode, microphone/TTS setup, and launch.
- **Dual AI Modes** — Switch cleanly between:
  - **Gemini Live Cloud** (`gemini-4-live` / `gemini-3.5-flash-lite` + `gemini-3.8-flash-tts`) for real-time bidirectional voice with minimal hardware requirements.
  - **100% Local Offline** (`qwen3.5:9b`, `qwen3-vl:8b`, `nomic-embed-text:latest`, `faster-whisper`, and `kokoro-v1.0.onnx`) so nothing leaves your machine.
- **Screen Area Ask (`Ctrl + Shift + A`)** — Drag a selection box anywhere on screen to capture and ask Yum about code, UI, diagrams, or documents right over your workflow.
- **Semantic Memory, To-Dos & Notes** — Persistent SQLite memory store (`data/yum_memory.db`) with embedding search, task manager (`data/todos.json`), timers/reminders, focus/routine tools, and markdown journaling.
- **Optional Obsidian Vault Integration (`tools/obsidian_tools.py`)** — Create new inbox notes, append timestamped daily log entries, search/read notes, and open them directly via `obsidian://`.
- **Isolated Browser Automation (`browser_manager.py`)** — Playwright-powered Chromium automation using a dedicated profile (`browser/profile/`) by default, or attaching via CDP only when explicitly enabled on port `9222`.
- **Offline Wake Word & Barge-In** — Built-in OpenWakeWord (`"Hey Yum"`, `models/wake_word/yum.onnx`), adaptive noise-floor VAD, and instant speech interruption.
- **Safety Confirmation Gates** — Explicit HUD confirmation prompts pause destructive OS commands, process closures, git operations, and sensitive browser actions until you approve.

---

## Architecture

```mermaid
flowchart LR
    HUD["Electron Dynamic Island HUD\n(desktop/)"] <-->|WebSocket 127.0.0.1:8765\nPer-Session Token Auth| Bridge["Local WS Bridge\n(server/bridge.py)"]
    Bridge <--> Engine["Yum Engine\n(yum_assistant.py)"]
    Engine --> Audio["Audio Pipeline\nOpenWakeWord · VAD · Whisper · Kokoro/Edge/Gemini TTS"]
    Engine --> LLM["AI Providers\nGemini Live Cloud | Local Ollama"]
    Engine --> Safety["Safety & Audit Gate\n(tools/safety.py · tools/audit.py)"]
    Safety --> Tools["Tools\nOS · Playwright · Memory · Projects · Obsidian"]
```

---

## Choosing Your AI Mode

| Feature | Gemini Live Cloud (`gemini_live`) | Local Ollama (`ollama`) |
| :--- | :--- | :--- |
| **Setup Effort** | Low — paste a Gemini API key in the Setup Wizard | Medium — install Ollama and pull models + Kokoro TTS |
| **Hardware Requirements** | Minimal (any modern Windows/Linux PC) | 8–16 GB+ RAM recommended; NVIDIA GPU speeds up inference & Whisper |
| **Voice Latency** | Very low (native bidirectional streaming via `gemini-4-live`) | Low–moderate (local `faster-whisper` + `qwen3.5:9b` + `kokoro`) |
| **Privacy** | Audio & prompts sent to Google Gemini API | **100% local & offline** — nothing leaves your machine |
| **Default Models** | `gemini-4-live`, `gemini-3.5-flash-lite`, `gemini-3.8-flash-tts` | `qwen3.5:9b`, `qwen3-vl:8b`, `nomic-embed-text:latest`, `small.en` |
| **Cost** | API usage (free tier available via Google AI Studio) | Free (local compute only) |

> **Tip:** You can switch modes or re-run configuration anytime from the **System Tray → Setup Wizard** or **Settings** drawer.

---

## Quick Start

### Windows 10/11

#### Option A: One-Click Setup (Recommended)

1. Clone or download this repository.
2. Double-click **`setup.bat`** (or run it in a terminal from the project root):
   ```bat
   setup.bat
   ```
3. `setup.bat` bootstraps `.venv`, installs dependencies, and launches the **Setup Wizard** to configure your profile, diagnostics, AI mode, mic/TTS, and `.env`.

#### Option B: Manual / Developer Setup

**Prerequisites:** Python **3.10+** (tested on 3.11), Node.js **18+**, optional [Ollama](https://ollama.com) (for Local mode), optional [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki).

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

cd desktop && npm install && cd ..

copy .env.example .env
:: Edit .env (set USER_NAME, LLM_PROVIDER, GEMINI_API_KEY or Ollama settings)

:: Optional (Local / Kokoro TTS mode only, ~354 MB into tts/):
python scripts/setup_models.py
ollama pull qwen3.5:9b
ollama pull nomic-embed-text:latest
:: Optional for screen vision tools:
ollama pull qwen3-vl:8b

launch_desktop.bat
```

### Linux (Ubuntu / Debian / Fedora / Arch)

#### Option A: One-Click Setup (Recommended)

```bash
chmod +x setup.sh launch_desktop.sh && ./setup.sh
```

> **Optional system packages** (audio capture, clipboard, media, and window automation):
> - **Debian / Ubuntu:** `sudo apt install portaudio19-dev xdotool playerctl xclip wl-clipboard pulseaudio-utils tesseract-ocr`
> - **Fedora:** `sudo dnf install portaudio-devel xdotool playerctl xclip wl-clipboard pulseaudio-utils tesseract`
> - **Arch:** `sudo pacman -S portaudio xdotool playerctl xclip wl-clipboard libpulse tesseract`
>
> *(WirePlumber's `wpctl` is also supported for PipeWire volume control. Windows-only `pycaw` is automatically skipped on Linux via `requirements.txt`.)*

#### Option B: Manual / Developer Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cd desktop && npm install && cd ..

cp .env.example .env
# Optional (Local / Kokoro mode):
python scripts/setup_models.py

./launch_desktop.sh
```

---

## Optional: Obsidian Vault Integration

Yum can create new notes in your Obsidian inbox, append timestamped entries to daily notes, and search/read/open notes via `obsidian://`.

Configure in `.env`:

```env
OBSIDIAN_VAULT_PATH=/path/to/your/Obsidian Vault
OBSIDIAN_INBOX_DIR=00 Inbox
OBSIDIAN_DAILY_DIR=01 Daily
```

- All read/write operations are strictly confined to the configured vault path (path traversal and symlinks outside the vault are blocked).
- If `OBSIDIAN_VAULT_PATH` is unset, Yum auto-detects `~/Desktop/Obsidian Vault` only if it contains a `.obsidian/` directory. Set `OBSIDIAN_VAULT_PATH=` (blank, uncommented) to disable it explicitly.

---

## Global Hotkeys

| Hotkey | Action |
| :--- | :--- |
| **`Win + Alt`** *(Windows)* / **`Super + Alt`** *(Linux)* | Wake Yum and start listening (or interrupt while speaking) |
| **`Alt + Y`** | Quick wake from the Electron HUD (`Win + Alt + Space` / `Super + Alt + Space` also supported) |
| **`Ctrl + Shift + Space`** | Toggle the quick-chat text input bar |
| **`Ctrl + Shift + A`** | **Screen Area Ask** — drag a box on screen to ask Yum about it |

> **Hands-free:** Say **`"Hey Yum"`** when `OWW_ENABLED=true`.  
> **Linux note:** Global hotkeys are managed directly by Electron on Linux. Under Wayland, compositors may restrict global shortcuts and `xdotool`; use X11/XWayland or bind a custom desktop shortcut if needed.

---

## Privacy & Safety

Yum runs locally with strict guardrails around desktop actions and user data:

- **Local-Only Authenticated Bridge** — Python ↔ Electron communication binds strictly to `127.0.0.1:8765`, requires a per-session random token (`data/.bridge_token`) verified with constant-time comparison, and rejects unauthorized origins.
- **Explicit Confirmation Gates** — High-risk actions (closing apps, destructive terminal/OS commands, git operations, and consequential browser interactions such as checkout, publish, delete, or password/card fields) pause for explicit HUD approval.
- **Isolated Browser Profile** — Playwright runs inside `browser/profile/` by default and only attaches to an existing browser session if CDP remote debugging is explicitly enabled on `localhost:9222`.
- **Secret & Data Hygiene** — `.env`, `data/`, `notes/`, `logs/`, `browser/profile/`, and large TTS weights are gitignored. API keys stay strictly in your local `.env`.
- **Hardened Electron Windows** — `contextIsolation: true`, `nodeIntegration: false`, blocked in-app navigation, and `http(s)://`-only external links.
- **Pre-Release Security Gate** — `scripts/check_release.py` checks version parity, required files, LF script endings, secret/token leaks, and personal path leaks.

See [SECURITY.md](SECURITY.md) for vulnerability reporting instructions.

---

## Building & Testing

**Build Windows binaries** (from `desktop/`):
```bat
cd desktop
npm run build:exe        :: Unpacked app (desktop/dist/win-unpacked/Yum.exe)
npm run build:installer  :: NSIS installer (desktop/dist/)
```

**Build Linux packages** (from `desktop/`):
```bash
cd desktop
npm run build:linux      # AppImage + .deb
npm run build:appimage   # AppImage only
npm run build:deb        # .deb only
```

**Run tests & release checks** (from project root):
```bash
python scripts/check_release.py
pytest
```

Launch built builds with `desktop\dist\win-unpacked\Yum.exe` / `launch_desktop.bat --prod` (Windows) or `./launch_desktop.sh --prod` (Linux).

---

## Troubleshooting

<details>
<summary><strong>Python not found or wrong version</strong></summary>

Ensure **Python 3.10+** is installed with **"Add python.exe to PATH"** checked. `setup.bat` / `launch_desktop.bat` automatically prefer `.venv\Scripts\python.exe` before falling back to system Python.
</details>

<details>
<summary><strong>Microphone not detected or wake word misses</strong></summary>

- Confirm your mic is enabled in OS sound settings and `MIC_ENABLED=true` in `.env`.
- Select a specific mic in the HUD **Settings** drawer, or adjust `INPUT_DEVICE_NAME_HINT` / `EXCLUDED_INPUT_DEVICE_HINTS`.
- For quiet mics, lower `OWW_THRESHOLD` (default `0.20`) or raise `AUDIO_INPUT_GAIN` (default `2.5`).
</details>

<details>
<summary><strong>Ollama not running or model missing</strong></summary>

Confirm Ollama is listening on `http://127.0.0.1:11434`, run `ollama list`, and pull missing models (`ollama pull qwen3.5:9b`, `ollama pull nomic-embed-text:latest`).
</details>

<details>
<summary><strong>Linux: Wayland, PortAudio, or AppImage FUSE</strong></summary>

- **Wayland:** Global hotkeys and `xdotool` are restricted by compositors; use X11/XWayland or OS-level shortcut bindings, and install `wl-clipboard` for clipboard tools.
- **PortAudio:** Install `portaudio19-dev` (Debian/Ubuntu), `portaudio-devel` (Fedora), or `portaudio` (Arch).
- **AppImage:** Install `libfuse2` or run with `--appimage-extract-and-run`.
</details>

<details>
<summary><strong>Relaunching the Setup Wizard & logs</strong></summary>

Right-click the **Yum** tray icon → **Setup Wizard**, or run `launch_desktop.bat --wizard` / `./launch_desktop.sh --wizard`. Runtime logs are written to `logs/yum_engine.log`.
</details>

---

## Project Structure

```text
.
├── .github/                  # CI workflow, issue forms & PR template
├── VERSION                   # Single-source semantic version (1.0.0)
├── version.py                # Python version loader & metadata helper
├── setup.bat / setup.sh      # One-click Windows & Linux bootstrap launchers
├── launch_desktop.bat / .sh  # Engine + Electron HUD launchers
├── setup_manager.py          # Setup Wizard backend & diagnostics
├── yum_assistant.py          # Main runtime orchestrator
├── config.py                 # Centralized .env & path configuration
├── memory.py                 # SQLite conversation & semantic memory store
├── browser_manager.py        # Isolated Playwright Chromium automation
├── wake_word.py              # OpenWakeWord ("Hey Yum") listener
├── hotkey.py                 # Global hotkey listener (Windows; Electron-managed on Linux)
├── setup_autostart.py        # OS startup registration (Windows .lnk / Linux XDG)
├── audio/                    # Mic VAD, faster-whisper STT, Kokoro/Edge/Gemini TTS
├── llm/                      # Gemini Live, Gemini, and Ollama clients & prompts
├── tools/                    # Fast router, safety gates, OS/browser/project/Obsidian tools
├── server/                   # Authenticated local WebSocket bridge (127.0.0.1:8765)
├── desktop/                  # Electron Dynamic Island HUD & Setup Wizard UI
├── scripts/                  # Model downloader, release gate & wake-word utilities
├── tests/                    # Pytest unit & integration suite
├── models/ & tts/            # Wake word (.onnx) and Kokoro TTS model assets
├── data/, notes/, logs/      # Local runtime state (gitignored)
├── CHANGELOG.md              # Release history
├── CONTRIBUTING.md           # Contributor guide
├── SECURITY.md               # Security policy & reporting
├── CODE_OF_CONDUCT.md        # Community guidelines
└── LICENSE                   # MIT License
```

---

## Contributing

Contributions are welcome! Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request, and run `pytest` plus `python scripts/check_release.py` before pushing.

## Security

Please report security issues privately following [SECURITY.md](SECURITY.md) — do not open public issues for vulnerabilities.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Yum AI Team.
