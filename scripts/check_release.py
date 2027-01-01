#!/usr/bin/env python3
"""
Pre-release verification gate for Yum AI Companion.

Checks:
1. Version consistency across VERSION, desktop/package.json, and version.py (if present).
2. Presence of required release files.
3. .gitignore coverage for sensitive/personal paths.
4. Secret and hardcoded personal path scan across tracked/source files.

Exit code: 0 if all checks pass, 1 if any check fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "VERSION",
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    ".env.example",
    "setup.bat",
    "launch_desktop.bat",
    "setup.sh",
    "launch_desktop.sh",
    "pytest.ini",
    "desktop/assets/icon.ico",
    "desktop/assets/icon.png",
]

LINUX_SHELL_SCRIPTS = [
    "setup.sh",
    "launch_desktop.sh",
]

REQUIRED_GITIGNORE_ENTRIES = [
    ".env",
    "data/.bridge_token",
    "data/yum_memory.db*",
    "logs/",
]

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")

# Build sensitive-pattern regexes dynamically so this script does not match itself.
SECRET_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("Google/Gemini API key", re.compile("AIza" + r"[0-9A-Za-z_-]{30,}")),
    ("OpenAI-style secret key", re.compile("sk-" + r"[A-Za-z0-9]{20,}")),
    ("GitHub classic token", re.compile("ghp_" + r"[0-9A-Za-z]{20,}")),
    ("GitHub fine-grained token", re.compile("github_pat_" + r"[0-9A-Za-z_]{20,}")),
    ("AWS access key", re.compile("AKIA" + r"[0-9A-Z]{16}")),
    ("Private key block", re.compile("BEGIN (?:RSA |OPENSSH |EC )?" + "PRIVATE KEY")),
]

PERSONAL_PATH_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("Hardcoded Windows user path", re.compile(r"[A-Za-z]:\\Users\\(?!<|username|your|user\b|example)[A-Za-z0-9._-]+", re.IGNORECASE)),
    ("Hardcoded macOS/Linux user path", re.compile(r"(?:/Users|/home)/(?!<|username|your|user\b|example)[A-Za-z0-9._-]+", re.IGNORECASE)),
]

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "__pycache__",
    "data",
    "logs",
    "browser",
    "tts",
    "models",
    ".pytest_cache",
}

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".ico",
    ".gif",
    ".webp",
    ".svg",
    ".onnx",
    ".bin",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".wav",
    ".mp3",
    ".ogg",
    ".zip",
    ".asar",
    ".db",
    ".sqlite",
    ".pyc",
    ".pyo",
    ".pdf",
    ".woff",
    ".woff2",
    ".ttf",
}


def check_version_consistency() -> Tuple[bool, str]:
    version_file = PROJECT_ROOT / "VERSION"
    if not version_file.exists():
        return False, "VERSION file is missing"

    version_str = version_file.read_text(encoding="utf-8").strip()
    if not SEMVER_RE.match(version_str):
        return False, f"VERSION '{version_str}' is not valid semver (X.Y.Z)"

    mismatches: List[str] = []

    pkg_path = PROJECT_ROOT / "desktop" / "package.json"
    if not pkg_path.exists():
        mismatches.append("desktop/package.json missing")
    else:
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
            pkg_ver = str(pkg.get("version", "")).strip()
            if pkg_ver != version_str:
                mismatches.append(f"desktop/package.json has '{pkg_ver}' != '{version_str}'")
        except Exception as exc:
            mismatches.append(f"desktop/package.json invalid JSON ({exc})")

    version_py = PROJECT_ROOT / "version.py"
    if version_py.exists():
        try:
            sys.path.insert(0, str(PROJECT_ROOT))
            import importlib

            mod = importlib.import_module("version")
            py_ver = None
            if hasattr(mod, "get_version") and callable(mod.get_version):
                py_ver = str(mod.get_version()).strip()
            elif hasattr(mod, "APP_VERSION"):
                py_ver = str(mod.APP_VERSION).strip()
            elif hasattr(mod, "__version__"):
                py_ver = str(mod.__version__).strip()

            if py_ver is not None and py_ver != version_str:
                mismatches.append(f"version.py reports '{py_ver}' != '{version_str}'")
        except Exception as exc:
            mismatches.append(f"failed to import version.py ({exc})")

    if mismatches:
        return False, "; ".join(mismatches)

    checked = ["VERSION", "desktop/package.json"]
    if version_py.exists():
        checked.append("version.py")
    return True, f"v{version_str} matched across {', '.join(checked)}"


def check_required_files() -> Tuple[bool, str]:
    missing = [rel for rel in REQUIRED_FILES if not (PROJECT_ROOT / rel).exists()]
    if missing:
        return False, f"Missing: {', '.join(missing)}"
    return True, f"All {len(REQUIRED_FILES)} required release files exist"


def check_gitignore() -> Tuple[bool, str]:
    gi_path = PROJECT_ROOT / ".gitignore"
    if not gi_path.exists():
        return False, ".gitignore is missing"

    lines = {
        line.strip()
        for line in gi_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    missing = [entry for entry in REQUIRED_GITIGNORE_ENTRIES if entry not in lines]
    if missing:
        return False, f"Missing .gitignore entries: {', '.join(missing)}"
    return True, "All sensitive/personal paths excluded"


def _iter_candidate_files() -> Iterable[Path]:
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            check=True,
        )
        raw_paths = [p for p in proc.stdout.decode("utf-8", errors="replace").split("\x00") if p]
        if raw_paths:
            for rel in raw_paths:
                path = PROJECT_ROOT / rel
                if path.is_file():
                    yield path
            return
    except Exception:
        pass

    for root, dirs, files in os.walk(PROJECT_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name in (".env", ".env.local"):
                continue
            yield Path(root) / name


TEST_FIXTURE_MARKERS = ("fake", "dummy", "example", "1234567890")


def _is_test_fixture_secret(rel_path: str, match_text: str) -> bool:
    if not rel_path.startswith("tests/"):
        return False
    lower = match_text.lower()
    return any(marker in lower for marker in TEST_FIXTURE_MARKERS)


def check_secrets_and_paths() -> Tuple[bool, str]:
    findings: List[str] = []
    scanned = 0

    for path in _iter_candidate_files():
        if path.suffix.lower() in BINARY_EXTENSIONS:
            continue
        if path.name in (".env", ".env.local"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        scanned += 1
        rel = path.relative_to(PROJECT_ROOT).as_posix()

        for label, pattern in SECRET_PATTERNS:
            for lineno, line in enumerate(text.splitlines(), start=1):
                match = pattern.search(line)
                if match and not _is_test_fixture_secret(rel, match.group(0)):
                    findings.append(f"{rel}:{lineno} ({label})")
                    break

        for label, pattern in PERSONAL_PATH_PATTERNS:
            for lineno, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    findings.append(f"{rel}:{lineno} ({label})")
                    break

    if findings:
        preview = ", ".join(findings[:8])
        extra = f" (+{len(findings) - 8} more)" if len(findings) > 8 else ""
        return False, f"Found {len(findings)} issue(s): {preview}{extra}"
    return True, f"Scanned {scanned} files; no leaked secrets or personal paths"


def check_shell_scripts_lf() -> Tuple[bool, str]:
    bad: List[str] = []
    for rel in LINUX_SHELL_SCRIPTS:
        path = PROJECT_ROOT / rel
        if not path.exists():
            bad.append(f"{rel} (missing)")
            continue
        raw = path.read_bytes()
        if b"\r\n" in raw or b"\r" in raw:
            bad.append(f"{rel} (contains CRLF/CR)")
    if bad:
        return False, f"Line ending issue: {', '.join(bad)}"
    return True, f"All {len(LINUX_SHELL_SCRIPTS)} shell scripts use LF line endings"


def check_requirements_cross_platform() -> Tuple[bool, str]:
    req_path = PROJECT_ROOT / "requirements.txt"
    if not req_path.exists():
        return False, "requirements.txt is missing"
    lines = [
        line.strip()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    pycaw_lines = [line for line in lines if re.match(r"^pycaw\b", line, re.IGNORECASE)]
    if not pycaw_lines:
        return True, "pycaw not listed (cross-platform clean)"
    ungated = [
        line
        for line in pycaw_lines
        if not re.search(r'sys_platform\s*==\s*["\']win32["\']', line)
    ]
    if ungated:
        return False, f"pycaw not gated for win32: {', '.join(ungated)}"
    return True, 'pycaw properly gated with sys_platform == "win32"'


def check_package_json_targets() -> Tuple[bool, str]:
    pkg_path = PROJECT_ROOT / "desktop" / "package.json"
    if not pkg_path.exists():
        return False, "desktop/package.json is missing"
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"desktop/package.json invalid JSON ({exc})"

    build = pkg.get("build", {})
    win_targets = build.get("win", {}).get("target", [])
    linux_cfg = build.get("linux", {})
    linux_targets = linux_cfg.get("target", [])
    issues: List[str] = []
    if not win_targets:
        issues.append("missing build.win.target")
    if not linux_targets:
        issues.append("missing build.linux.target")
    linux_icon = linux_cfg.get("icon")
    if not linux_icon or not (PROJECT_ROOT / "desktop" / linux_icon).exists():
        issues.append(f"missing build.linux.icon ({linux_icon})")
    if issues:
        return False, "; ".join(issues)
    return True, f"win={win_targets}, linux={linux_targets}"


def main() -> int:
    checks = [
        ("Version consistency", check_version_consistency),
        ("Required release files", check_required_files),
        ("Linux shell script LF check", check_shell_scripts_lf),
        ("Cross-platform requirements", check_requirements_cross_platform),
        ("Desktop Win & Linux targets", check_package_json_targets),
        (".gitignore security rules", check_gitignore),
        ("Secret & personal path scan", check_secrets_and_paths),
    ]

    results: List[Tuple[str, bool, str]] = []
    for name, fn in checks:
        passed, detail = fn()
        results.append((name, passed, detail))

    print("=" * 72)
    print("  Yum AI Companion — Pre-Release Gate Check")
    print("=" * 72)
    print(f"{'CHECK':<30} {'STATUS':<8} DETAILS")
    print("-" * 72)
    for name, passed, detail in results:
        status = "PASS" if passed else "FAIL"
        print(f"{name:<30} {status:<8} {detail}")
    print("=" * 72)

    all_passed = all(passed for _, passed, _ in results)
    print(f"OVERALL: {'PASS' if all_passed else 'FAIL'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
