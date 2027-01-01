# Security Policy

## Supported Versions

Security fixes are applied to the latest release on the default branch.

| Version | Supported |
| :--- | :--- |
| `1.0.x` | :white_check_mark: |
| `< 1.0.0` | :x: |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues or pull requests.**

Report vulnerabilities privately using GitHub's **Private Vulnerability Reporting** feature on this repository (**Security → Advisories → Report a vulnerability**).

Please include:
- A clear description of the issue and its potential impact.
- Steps to reproduce or a minimal proof of concept.
- Your OS, Python/Electron versions, and AI mode (`gemini_live` vs `ollama`).

We will acknowledge receipt as soon as possible and coordinate a fix before public disclosure.

## Security Model Overview

Because Yum can interact with local files, apps, terminals, and an automated browser, it enforces defense-in-depth defaults:

- **Local-Only Authenticated Bridge:** The WebSocket bridge binds strictly to `127.0.0.1:8765`, requires a per-session token (`data/.bridge_token`) checked with constant-time comparison, and rejects unauthorized origins.
- **Confirmation Gates:** Destructive OS/app/git actions and consequential browser interactions (payments, deletions, publishing, sensitive form inputs) require explicit user approval in the HUD.
- **Isolated Browser Automation:** Playwright runs in a dedicated `browser/profile/` directory by default and only attaches to a running browser when CDP remote debugging is explicitly enabled on `localhost:9222`.
- **Path Boundaries:** File, project, and Obsidian vault tools verify paths resolve inside approved roots and block protected system paths and symlink escapes.
- **Electron Hardening:** Renderer windows enforce `contextIsolation: true`, `nodeIntegration: false`, blocked in-app navigation, and `http(s)://`-only external links.
- **Secret Hygiene:** Credentials belong strictly in `.env` (gitignored). Never paste API keys into issues, logs, or screenshots.
