# Contributing to Yum AI Companion

Thanks for helping improve **Yum AI Companion**! Keep changes focused, cross-platform safe, and easy to review.

## Getting Started

1. Fork the repository and create a feature branch from `master`.
2. Set up the development environment:
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # Linux:   source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   cd desktop && npm install && cd ..
   ```
3. Copy `.env.example` to `.env` for local testing. **Never commit `.env`.**

## Before Opening a Pull Request

Run both checks from the project root:

```bash
python scripts/check_release.py
pytest
```

Please make sure:
- **No secrets or personal paths** are included in code, tests, docs, or screenshots (use neutral fixtures in `tests/`).
- **Cross-platform compatibility** is preserved: guard Windows-only imports (`ctypes.windll`, `pycaw`, `winreg`, `os.startfile`) and keep Linux fallbacks working.
- **Shell scripts (`.sh`) use LF line endings** (enforced by `.gitattributes` and `scripts/check_release.py`).
- **Safety gates stay strict**: any new destructive OS, file, git, or browser tool must be registered in `tools/audit.py` and gated appropriately in `tools/safety.py` / `tools/dispatcher.py`.
- **Electron security stays intact**: keep `contextIsolation: true`, `nodeIntegration: false`, and strict navigation/origin checks.

## Reporting Bugs & Requesting Features

Use the GitHub Issue templates so reports include the OS, AI mode (`gemini_live` vs `ollama`), and reproduction steps. For **security vulnerabilities**, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Code of Conduct

By participating in this project, you agree to follow our [Code of Conduct](CODE_OF_CONDUCT.md).
