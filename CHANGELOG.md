# Changelog

All notable changes to **Yum AI Companion** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Optional Obsidian Vault Integration (`tools/obsidian_tools.py`, `config.py`, `tools/registry.py`)**
  - Create new Markdown notes in the inbox (`obsidian_create_note`), append timestamped daily log entries (`obsidian_append_daily`), search/read notes (`obsidian_search_notes`, `obsidian_read_note`), and open notes via `obsidian://` (`obsidian_open_note`).
  - Strict vault boundary checks (blocks path traversal and symlink escapes outside `OBSIDIAN_VAULT_PATH`).
  - Documented `OBSIDIAN_VAULT_PATH`, `OBSIDIAN_INBOX_DIR`, and `OBSIDIAN_DAILY_DIR` in `.env.example` and `README.md`.
- **Open-Source Community & CI Files**
  - Added `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, GitHub Issue Forms & PR template (`.github/`), and GitHub Actions CI (`.github/workflows/ci.yml`).
  - Added `repository`, `homepage`, and `bugs` metadata in `desktop/package.json`.

### Changed
- **Dynamic Island HUD & Overlay Polish (`desktop/src/`)** — Updated HUD layout, styling, overlay rendering, and interaction handling.
- **Browser, Project & Windows Tools (`tools/`, `llm/live_session.py`, `yum_assistant.py`)** — Added `close_project`, improved active window/media/note workflows, and expanded test coverage.
- **README & Release Hygiene (`README.md`, `scripts/check_release.py`, `.gitignore`)** — Polished README with architecture diagram and badges, expanded secret/path scanners (GitHub tokens, AWS keys, private keys, generic user paths), removed personal references from schemas/tests/release checks, and clarified isolated browser vs optional CDP attach behavior.

## [v1.0.0] — 2026-12-26

First public stable release of **Yum AI Companion** for **Windows 10/11 and Linux**.

### Added
- **First-Run Setup Wizard (`setup.bat`, `setup_manager.py`, `desktop/src/wizard.*`)**
  - Guided onboarding workflow covering **Profile**, **System Diagnostics**, **AI Mode (Gemini Live or Local Ollama)**, **Voice / Mic / TTS download**, and **Launch**.
  - Automatic first-run detection when `.env` is missing, plus ability to relaunch the wizard anytime from the System Tray or Settings drawer.
  - Masked credential handling so `GEMINI_API_KEY` is never exposed in logs, CLI arguments, or UI status responses.
- **System Diagnostics (`setup_manager.py`)**
  - Automated environment checks for Python, Node.js, GPU/CUDA availability, microphone devices, disk space, Kokoro TTS assets, and Ollama connectivity.
- **Versioning & Packaging (`VERSION`, `version.py`, `desktop/package.json`)**
  - Single-source version string (`1.0.0`) exposed across Python and the Electron HUD.
  - Standalone Windows executable (`npm run build:exe`), portable build (`npm run build:portable`), and installer (`npm run build:installer`) targets.
- **Dynamic Island HUD (`desktop/`)**
  - Always-on-top monochrome overlay with animated face avatar, live audio waveform visualizer, streaming captions, and expandable drawer for chat, to-dos, semantic memory, timers, and settings.
  - Global hotkeys: `Win + Alt` (wake/interrupt), `Alt + Y` / `Win + Alt + Space` (quick wake), `Ctrl + Shift + Space` (quick chat), and `Ctrl + Shift + A` (Screen Area Ask).
  - Windows Startup registration toggle (`setup_autostart.py`).
- **Dual AI Pipelines (`llm/`, `audio/`)**
  - **Gemini Live Cloud Mode** — Real-time low-latency bidirectional voice with `gemini-4-live`, `gemini-3.5-flash-lite`, and `gemini-3.8-flash-tts`.
  - **100% Local Ollama Mode** — Offline pipeline powered by `qwen3.5:9b`, optional `qwen3-vl:8b` vision, `nomic-embed-text:latest` embeddings, `faster-whisper` STT (auto CUDA/CPU detection), Kokoro ONNX TTS (`tts/kokoro-v1.0.onnx`), and Edge TTS fallback option.
  - Offline `"Hey Yum"` wake word detection via OpenWakeWord (`models/wake_word/yum.onnx`), adaptive VAD, and barge-in interruption.
- **Tools, Memory & Browser Automation (`tools/`, `memory.py`, `browser_manager.py`)**
  - Persistent SQLite semantic memory (`data/yum_memory.db`), to-do list (`data/todos.json`), timers/reminders, focus/routine tools, journaling, git tools, and Playwright Chromium automation using an isolated profile (`browser/profile/`).
- **Cross-Platform Linux Support**
  - **Linux XDG Autostart (`setup_autostart.py`)** — Native `~/.config/autostart/yum-assistant.desktop` enable/disable/status support alongside existing Windows `.lnk` Startup integration.
  - **Linux OS Tool Fallbacks (`tools/`, `browser_manager.py`)** — Guarded all Windows-only imports/calls (`ctypes.windll`, `pycaw`, `winreg`, `os.startfile`) and added native Linux fallbacks for volume (`wpctl`/`pactl`/`amixer`), brightness (`brightnessctl`), power/lock (`systemctl`/`loginctl`), Trash (`~/.local/share/Trash`), clipboard (`wl-copy`/`xclip`/`xsel`), media (`playerctl`), window/input (`xdotool`), `xdg-open`, `bash`/`sh`, and Chrome/Chromium/Brave binary discovery.
  - **Linux Setup, Launcher & Packaging (`setup.sh`, `launch_desktop.sh`, `desktop/package.json`, `requirements.txt`)** — One-click LF-normalized Linux bootstrap and launcher scripts, `sys_platform == "win32"` marker gating for `pycaw`, and Electron `AppImage` / `.deb` build targets (`build:linux`, `build:appimage`, `build:deb`).
  - **Platform-Aware Setup Wizard & HUD (`desktop/`)** — Platform-specific Python discovery (`.venv/bin/python`), POSIX process teardown (`SIGTERM`/`SIGKILL`), tray PNG icon handling, `Super + Alt` / `setup.sh` copy, and optional Linux helper diagnostics (`linux_tools`).
- **Testing & Release Verification (`tests/`, `scripts/check_release.py`)**
  - Automated `pytest` suite covering bridge security, live audio, memory & history, core tools, safety gates, and setup manager contracts.
  - Release readiness verification script (`python scripts/check_release.py`).

### Security
- **Local WebSocket Bridge Hardening (`server/bridge.py`)**
  - Bound strictly to `127.0.0.1:8765` with per-session token authentication (`data/.bridge_token`), constant-time token comparison, and strict Electron/local origin filtering.
- **Safety Confirmation Gates (`tools/safety.py`, `desktop/`)**
  - Explicit UI confirmation prompts required before destructive OS/app/git commands or consequential browser actions (payments, deletions, publishing, sensitive form inputs).
- **Electron Window Lockdown (`desktop/main.js`, `desktop/wizard_preload.js`)**
  - Enforced `contextIsolation: true`, `nodeIntegration: false`, blocked in-app navigation, and restricted external links to `http(s)://`.
