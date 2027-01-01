"""
Unit tests for version.py, setup_manager.py, config.py versioning/setup flags,
and server/bridge.py app_info WebSocket messages.

All tests use isolated tmp_path files and never touch the workspace's real .env.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import config
import server.bridge as bridge_mod
import setup_manager
import version as version_mod


# ============================================================
# 1. version.py & config.py
# ============================================================

def test_version_reads_project_version_file(tmp_path):
    ver_file = tmp_path / "VERSION"
    ver_file.write_text("2.3.4\n", encoding="utf-8")
    assert version_mod.read_version(ver_file) == "2.3.4"


def test_version_fallback_when_missing_or_empty(tmp_path):
    missing = tmp_path / "NO_SUCH_VERSION"
    assert version_mod.read_version(missing) == "1.0.0"

    empty = tmp_path / "EMPTY_VERSION"
    empty.write_text("   \n  ", encoding="utf-8")
    assert version_mod.read_version(empty) == "1.0.0"


def test_version_exports_and_info():
    info = version_mod.get_version_info()
    assert version_mod.APP_NAME == "Yum AI Companion"
    assert version_mod.BUILD_CHANNEL == "stable"
    assert isinstance(version_mod.APP_VERSION, str) and version_mod.APP_VERSION
    assert isinstance(version_mod.APP_DESCRIPTION, str) and version_mod.APP_DESCRIPTION
    assert info == {
        "name": version_mod.APP_NAME,
        "version": version_mod.APP_VERSION,
        "channel": version_mod.BUILD_CHANNEL,
        "description": version_mod.APP_DESCRIPTION,
    }


def test_config_exports_version_and_setup_flag():
    assert config.APP_NAME == version_mod.APP_NAME
    assert config.APP_VERSION == version_mod.APP_VERSION
    assert config.BUILD_CHANNEL == version_mod.BUILD_CHANNEL
    assert isinstance(config.SETUP_COMPLETED, bool)


# ============================================================
# 2. is_setup_needed()
# ============================================================

def test_is_setup_needed_missing_env(tmp_path):
    env_file = tmp_path / ".env"
    assert setup_manager.is_setup_needed(env_file) is True


def test_is_setup_needed_fresh_empty_env(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "USER_NAME=\nGEMINI_API_KEY=\nLLM_PROVIDER=ollama\nSETUP_COMPLETED=false\n",
        encoding="utf-8",
    )
    assert setup_manager.is_setup_needed(env_file) is True


def test_is_setup_needed_existing_configured_env_with_api_key(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=AIzaSyExampleKey1234567890\n", encoding="utf-8")
    assert setup_manager.is_setup_needed(env_file) is False


def test_is_setup_needed_existing_configured_env_with_user_name(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("USER_NAME=Alex\nLLM_PROVIDER=ollama\n", encoding="utf-8")
    assert setup_manager.is_setup_needed(env_file) is False


def test_is_setup_needed_explicit_setup_completed(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("SETUP_COMPLETED=true\nUSER_NAME=\nGEMINI_API_KEY=\n", encoding="utf-8")
    assert setup_manager.is_setup_needed(env_file) is False


# ============================================================
# 3. read_env_config() & secret masking
# ============================================================

def test_mask_secret_formats_safely():
    assert setup_manager.mask_secret("") == ""
    assert setup_manager.mask_secret(None) == ""
    assert setup_manager.mask_secret("short") == "•••••"
    assert setup_manager.mask_secret("AIzaSySuperSecretValue1234") == "AIza••••••1234"


def test_read_env_config_masks_api_key_and_falls_back_to_example(tmp_path):
    example_file = tmp_path / ".env.example"
    example_file.write_text(
        "LLM_PROVIDER=ollama\nOLLAMA_MODEL=qwen3.5:9b\nKOKORO_VOICE=bf_alice\nMIC_ENABLED=true\n",
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    raw_secret = "AIzaSyFakeTestKeyForUnitTests9876"
    env_file.write_text(
        f"USER_NAME=Jordan\nLLM_PROVIDER=gemini_live\nGEMINI_API_KEY={raw_secret}\nMIC_ENABLED=false\n",
        encoding="utf-8",
    )

    data = setup_manager.read_env_config(env_path=env_file, example_path=example_file)
    serialized = json.dumps(data)

    assert raw_secret not in serialized
    assert data["env_exists"] is True
    assert data["setup_completed"] is False
    assert data["setup_needed"] is False

    cfg = data["config"]
    assert "GEMINI_API_KEY" not in cfg
    assert cfg["GEMINI_API_KEY_SET"] is True
    assert cfg["GEMINI_API_KEY_MASKED"] == "AIza••••••9876"
    assert cfg["USER_NAME"] == "Jordan"
    assert cfg["LLM_PROVIDER"] == "gemini_live"
    assert cfg["OLLAMA_MODEL"] == "qwen3.5:9b"
    assert cfg["KOKORO_VOICE"] == "bf_alice"
    assert cfg["MIC_ENABLED"] is False
    assert cfg["OWW_ENABLED"] is True
    assert cfg["MEMORY_ENABLED"] is True
    assert cfg["SETUP_COMPLETED"] is False


def test_read_env_config_when_env_missing(tmp_path):
    example_file = tmp_path / ".env.example"
    example_file.write_text("LLM_PROVIDER=ollama\nTTS_PROVIDER=edge\n", encoding="utf-8")
    env_file = tmp_path / ".env"

    data = setup_manager.read_env_config(env_path=env_file, example_path=example_file)
    assert data["env_exists"] is False
    assert data["setup_completed"] is False
    assert data["setup_needed"] is True
    assert data["config"]["GEMINI_API_KEY_SET"] is False
    assert data["config"]["GEMINI_API_KEY_MASKED"] == ""
    assert data["config"]["TTS_PROVIDER"] == "edge"


# ============================================================
# 4. save_env_config() — merging, comments, secrets, injection
# ============================================================

def test_save_env_config_merges_and_preserves_comments_and_unknown_keys(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# User header comment\n"
        "USER_NAME=OldName\n"
        "GEMINI_API_KEY=AIzaSyOriginalKey00001111\n"
        "# Custom secret not in allowlist must stay untouched\n"
        "MY_CUSTOM_FLAG=keep_me\n",
        encoding="utf-8",
    )

    res = setup_manager.save_env_config(
        {
            "USER_NAME": "NewName",
            "LLM_PROVIDER": "gemini_live",
            "GEMINI_API_KEY": "AIza••••••1111",  # masked -> must preserve original
            "MIC_ENABLED": False,
        },
        env_path=env_file,
    )
    assert res["ok"] is True
    assert res["env_path"] == str(env_file)

    text = env_file.read_text(encoding="utf-8")
    assert "# User header comment" in text
    assert "# Custom secret not in allowlist must stay untouched" in text
    assert "MY_CUSTOM_FLAG=keep_me" in text
    assert "USER_NAME=NewName" in text
    assert "GEMINI_API_KEY=AIzaSyOriginalKey00001111" in text
    assert "LLM_PROVIDER=gemini_live" in text
    assert "MIC_ENABLED=false" in text
    assert "SETUP_COMPLETED=true" in text


def test_save_env_config_empty_key_preserves_and_clear_flag_clears(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=AIzaSyKeepThisKey5555\n", encoding="utf-8")

    # Empty string preserves existing key
    setup_manager.save_env_config({"GEMINI_API_KEY": ""}, env_path=env_file)
    assert "GEMINI_API_KEY=AIzaSyKeepThisKey5555" in env_file.read_text(encoding="utf-8")

    # Explicit CLEAR_GEMINI_API_KEY clears it
    setup_manager.save_env_config({"CLEAR_GEMINI_API_KEY": True}, env_path=env_file)
    parsed = setup_manager.parse_env_file(env_file)
    assert parsed["GEMINI_API_KEY"] == ""


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"USER_NAME": "Alice\nGEMINI_API_KEY=hacked"},
        {"USER_NAME": "Alice\r\nEVIL=1"},
        {"GEMINI_API_KEY": "AIza12345\x00evil"},
        {"UNSUPPORTED_INJECTION_KEY": "value"},
    ],
)
def test_save_env_config_blocks_injection_and_unknown_keys(tmp_path, bad_payload):
    env_file = tmp_path / ".env"
    env_file.write_text("USER_NAME=SafeUser\n", encoding="utf-8")

    with pytest.raises(ValueError):
        setup_manager.save_env_config(bad_payload, env_path=env_file)

    # Original file remains untouched on validation error
    assert env_file.read_text(encoding="utf-8") == "USER_NAME=SafeUser\n"


def test_save_env_config_seeds_from_example_when_missing(tmp_path):
    example_file = tmp_path / ".env.example"
    example_file.write_text("# Example header\nUSER_NAME=\nLLM_PROVIDER=ollama\n", encoding="utf-8")
    env_file = tmp_path / ".env"

    res = setup_manager.save_env_config(
        {"USER_NAME": "Sam"},
        env_path=env_file,
        example_path=example_file,
    )
    assert res["ok"] is True
    text = env_file.read_text(encoding="utf-8")
    assert "# Example header" in text
    assert "USER_NAME=Sam" in text
    assert "SETUP_COMPLETED=true" in text


# ============================================================
# 5. --check --json diagnostics shape & --test-provider
# ============================================================

def test_run_diagnostics_output_shape(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setattr(
        setup_manager,
        "_probe_ollama",
        lambda url, timeout=2.0: {"reachable": False, "url": "http://127.0.0.1:11434", "models": []},
    )
    monkeypatch.setattr(
        setup_manager,
        "_check_audio_devices",
        lambda: {"ok": True, "input_devices": [{"index": 0, "name": "Test Mic"}]},
    )

    diag = setup_manager.run_diagnostics(env_path=env_file)

    assert diag["app"] == {
        "name": version_mod.APP_NAME,
        "version": version_mod.APP_VERSION,
        "channel": version_mod.BUILD_CHANNEL,
    }
    assert diag["setup_needed"] is True
    assert diag["env_exists"] is False
    assert set(diag["python"].keys()) == {"ok", "version", "executable"}
    assert set(diag["packages"].keys()) == {"ok", "missing", "installed"}
    assert set(diag["hardware"].keys()) == {
        "cuda_available",
        "whisper_recommended_device",
        "whisper_recommended_model",
    }
    assert set(diag["ollama"].keys()) == {"reachable", "url", "models"}
    assert set(diag["tts_models"].keys()) == {
        "kokoro_ready",
        "model_exists",
        "voices_exists",
        "total_mb",
    }
    assert diag["audio"] == {"ok": True, "input_devices": [{"index": 0, "name": "Test Mic"}]}
    assert "tesseract_available" in diag["ocr"]
    assert set(diag["wake_word"].keys()) == {"custom_model_exists", "path"}


def test_test_provider_gemini_uses_header_never_query_string(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    secret = "AIzaSyUnitTestOnlySecretKey9999"
    env_file.write_text(f"GEMINI_API_KEY={secret}\n", encoding="utf-8")

    captured = {}

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"models": [{"name": "models/gemini-2.5-flash"}]}).encode("utf-8")

    def fake_urlopen(req, timeout=8.0):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        return FakeResp()

    monkeypatch.setattr(setup_manager.urllib.request, "urlopen", fake_urlopen)

    res = setup_manager.test_provider({"provider": "gemini_live"}, env_path=env_file)
    assert res["ok"] is True
    assert res["provider"] == "gemini_live"
    assert "gemini-2.5-flash" in res["models"]
    assert secret not in captured["url"]
    assert "key=" not in captured["url"]
    header_keys = {k.lower(): v for k, v in captured["headers"].items()}
    assert header_keys["x-goog-api-key"] == secret
    assert secret not in json.dumps(res)


def test_test_provider_gemini_redacts_key_on_error(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    secret = "AIzaSyNeverLeakThisInErrors1234"

    def fake_urlopen(req, timeout=8.0):
        raise RuntimeError(f"boom with {secret}")

    monkeypatch.setattr(setup_manager.urllib.request, "urlopen", fake_urlopen)
    res = setup_manager.test_provider(
        {"provider": "gemini", "gemini_api_key": secret},
        env_path=env_file,
    )
    assert res["ok"] is False
    assert secret not in res["message"]
    assert "[REDACTED]" in res["message"]


def test_test_provider_ollama_reachable_and_unreachable(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setattr(
        setup_manager,
        "_probe_ollama",
        lambda url, timeout=5.0: {"reachable": True, "url": "http://127.0.0.1:11434", "models": ["qwen3.5:9b"]},
    )
    ok_res = setup_manager.test_provider(
        {"provider": "ollama", "ollama_url": "http://127.0.0.1:11434/api/chat"},
        env_path=env_file,
    )
    assert ok_res["ok"] is True
    assert ok_res["provider"] == "ollama"
    assert ok_res["models"] == ["qwen3.5:9b"]

    monkeypatch.setattr(
        setup_manager,
        "_probe_ollama",
        lambda url, timeout=5.0: {"reachable": False, "url": "http://127.0.0.1:11434", "models": []},
    )
    fail_res = setup_manager.test_provider({"provider": "ollama"}, env_path=env_file)
    assert fail_res["ok"] is False
    assert fail_res["models"] == []


def test_download_tts_models_skip_and_stream_events(tmp_path, monkeypatch):
    existing = tmp_path / "kokoro-v1.0.onnx"
    existing.write_bytes(b"already-here")

    class FakeResp:
        headers = {"content-length": "8"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=262144):
            yield b"1234"
            yield b"5678"

    import requests as req_mod
    monkeypatch.setattr(req_mod, "get", lambda url, stream=True, timeout=60: FakeResp())

    events = []
    ok = setup_manager.download_tts_models(tts_dir=tmp_path, emit=events.append)
    assert ok is True
    assert (tmp_path / "voices-v1.0.bin").read_bytes() == b"12345678"

    event_types = [(e["file"], e["event"]) for e in events]
    assert ("kokoro-v1.0.onnx", "skip") in event_types
    assert ("voices-v1.0.bin", "start") in event_types
    assert ("voices-v1.0.bin", "done") in event_types
    for ev in events:
        assert {"event", "file", "downloaded_mb", "total_mb", "percent", "message"} <= set(ev.keys())


def test_cli_save_and_get_config_via_stdin(tmp_path):
    env_file = tmp_path / ".env"
    secret = "AIzaSyCliStdinSecretKey4321"
    payload = json.dumps({
        "USER_NAME": "Taylor",
        "LLM_PROVIDER": "gemini_live",
        "GEMINI_API_KEY": secret,
    })

    save_proc = subprocess.run(
        [sys.executable, str(Path(setup_manager.__file__)), "--save-config", "--env-path", str(env_file)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )
    assert save_proc.returncode == 0
    save_out = json.loads(save_proc.stdout)
    assert save_out["ok"] is True
    assert secret not in save_proc.stdout

    get_proc = subprocess.run(
        [sys.executable, str(Path(setup_manager.__file__)), "--get-config", "--json", "--env-path", str(env_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert get_proc.returncode == 0
    assert secret not in get_proc.stdout
    get_out = json.loads(get_proc.stdout)
    assert get_out["setup_completed"] is True
    assert get_out["setup_needed"] is False
    assert get_out["config"]["USER_NAME"] == "Taylor"
    assert get_out["config"]["GEMINI_API_KEY_SET"] is True
    assert get_out["config"]["GEMINI_API_KEY_MASKED"] == "AIza••••••4321"


# ============================================================
# 6. server/bridge.py — app_info on connect & get_app_info
# ============================================================

class _DummyWS:
    def __init__(self, remote_address=("127.0.0.1", 55555)):
        self.remote_address = remote_address


def test_bridge_emits_app_info_on_auth_and_on_get_app_info(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge_mod, "TOKEN_FILE", tmp_path / ".bridge_token")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini_live")
    monkeypatch.setattr(config, "TTS_PROVIDER", "gemini")
    monkeypatch.setattr(config, "MIC_ENABLED", True)
    monkeypatch.setattr(config, "USER_NAME", "Alex")

    b = bridge_mod.YumBridge(host="127.0.0.1", port=0)
    sent_unicast = []
    sent_broadcast = []
    monkeypatch.setattr(b, "send_to", lambda ws, payload: sent_unicast.append((ws, payload)))
    monkeypatch.setattr(b, "broadcast", lambda payload: sent_broadcast.append(payload))

    ws = _DummyWS()

    # Unauthenticated get_app_info is rejected
    b._handle_client_message({"type": "get_app_info"}, ws)
    assert sent_unicast == []

    # Valid AUTH sends AUTH_SUCCESS, INITIAL_STATE, and app_info to the connecting client
    b._handle_client_message({"type": "AUTH", "token": b.auth_token}, ws)
    auth_types = [p["type"] for _, p in sent_unicast]
    assert "AUTH_SUCCESS" in auth_types
    assert "INITIAL_STATE" in auth_types
    assert "app_info" in auth_types
    assert sent_broadcast == []

    app_info_msgs = [p for _, p in sent_unicast if p["type"] == "app_info"]
    assert app_info_msgs[-1] == {
        "type": "app_info",
        "name": version_mod.APP_NAME,
        "version": version_mod.APP_VERSION,
        "channel": version_mod.BUILD_CHANNEL,
        "llm_provider": "gemini_live",
        "tts_provider": "gemini",
        "mic_enabled": True,
        "user_name": "Alex",
    }

    # Explicit lowercase get_app_info unicasts app_info again
    sent_unicast.clear()
    b._handle_client_message({"type": "get_app_info"}, ws)
    assert len(sent_unicast) == 1
    assert sent_unicast[0][0] is ws
    assert sent_unicast[0][1]["type"] == "app_info"
    assert sent_unicast[0][1]["version"] == version_mod.APP_VERSION
    assert sent_broadcast == []


# ============================================================
# 7. Linux Cross-Platform Support (Autostart, Hotkey, STT, Diagnostics)
# ============================================================

def test_linux_xdg_autostart_lifecycle(tmp_path, monkeypatch):
    import setup_autostart

    fake_root = tmp_path / "yum_repo"
    fake_root.mkdir()
    launcher_sh = fake_root / "launch_desktop.sh"
    launcher_sh.write_text("#!/usr/bin/env bash\n", encoding="utf-8")

    xdg_config = tmp_path / "xdg_config"
    monkeypatch.setattr(setup_autostart.sys, "platform", "linux")
    monkeypatch.setattr(setup_autostart, "PROJECT_ROOT", fake_root)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_config))

    expected_desktop = xdg_config / "autostart" / "yum-assistant.desktop"
    assert setup_autostart.get_autostart_path() == expected_desktop
    assert setup_autostart.get_launcher_path() == launcher_sh
    assert setup_autostart.is_autostart_enabled() is False

    # Enable autostart creates a valid XDG .desktop entry
    assert setup_autostart.enable_autostart() is True
    assert setup_autostart.is_autostart_enabled() is True
    assert expected_desktop.is_file()

    content = expected_desktop.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in content
    assert "Type=Application" in content
    assert "Name=Yum AI Companion" in content
    assert f'Exec=/usr/bin/env bash "{launcher_sh}"' in content
    assert f"Path={fake_root}" in content
    assert "X-GNOME-Autostart-enabled=true" in content

    # Disable removes the .desktop entry cleanly
    assert setup_autostart.disable_autostart() is True
    assert setup_autostart.is_autostart_enabled() is False
    assert not expected_desktop.exists()


def test_linux_autostart_prefers_appimage_over_script(tmp_path, monkeypatch):
    import setup_autostart

    fake_root = tmp_path / "yum_repo"
    dist_dir = fake_root / "desktop" / "dist"
    dist_dir.mkdir(parents=True)
    (fake_root / "launch_desktop.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    appimage = dist_dir / "Yum-AI-Companion-1.0.0.AppImage"
    appimage.write_bytes(b"fake-appimage")

    monkeypatch.setattr(setup_autostart.sys, "platform", "linux")
    monkeypatch.setattr(setup_autostart, "PROJECT_ROOT", fake_root)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    assert setup_autostart.get_launcher_path() == appimage
    assert setup_autostart.enable_autostart() is True
    content = setup_autostart.get_linux_autostart_path().read_text(encoding="utf-8")
    assert f'Exec="{appimage}"' in content


def test_hotkey_listener_safe_on_linux(monkeypatch, capsys):
    import hotkey

    monkeypatch.setattr(hotkey.sys, "platform", "linux")
    listener = hotkey.HotkeyListener(on_wake=lambda: None)
    assert listener._user32 is None
    assert listener.start() is False
    out = capsys.readouterr().out
    assert "Electron" in out
    assert "Super+Alt+Space" in out
    listener.stop()


def test_stt_cuda_config_safe_on_linux(tmp_path, monkeypatch):
    import audio.stt as stt_mod

    fake_cuda_lib = tmp_path / "cuda_lib64"
    fake_cuda_lib.mkdir()
    monkeypatch.setattr(stt_mod.sys, "platform", "linux")
    monkeypatch.setattr(stt_mod, "_cuda_dlls_configured", False)
    monkeypatch.setenv("LD_LIBRARY_PATH", str(fake_cuda_lib))

    stt_mod._configure_cuda_dlls()
    assert str(fake_cuda_lib) in stt_mod.os.environ.get("LD_LIBRARY_PATH", "")


def test_setup_manager_diagnostics_linux_fields(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    fake_root = tmp_path / "repo"
    venv_py = fake_root / ".venv" / "bin" / "python"
    venv_py.parent.mkdir(parents=True)
    venv_py.write_text("", encoding="utf-8")

    monkeypatch.setattr(setup_manager.sys, "platform", "linux")
    monkeypatch.setattr(setup_manager, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(
        setup_manager,
        "_probe_ollama",
        lambda url, timeout=2.0: {"reachable": False, "url": "http://127.0.0.1:11434", "models": []},
    )
    monkeypatch.setattr(
        setup_manager,
        "_check_audio_devices",
        lambda: {"ok": True, "input_devices": [{"index": 0, "name": "PipeWire Mic"}]},
    )

    fake_tess = tmp_path / "tesseract"
    fake_tess.write_text("", encoding="utf-8")

    def fake_which(cmd):
        mapping = {
            "tesseract": str(fake_tess),
            "xdotool": "/usr/bin/xdotool",
            "wpctl": "/usr/bin/wpctl",
            "wl-copy": "/usr/bin/wl-copy",
        }
        return mapping.get(cmd)

    monkeypatch.setattr(setup_manager.shutil, "which", fake_which)

    diag = setup_manager.run_diagnostics(env_path=env_file)
    assert diag["platform"] == "linux"
    assert diag["os_name"] == "Linux"
    assert diag["python"]["executable"] == str(venv_py)
    assert "pycaw" not in setup_manager._get_required_packages()
    assert diag["ocr"]["tesseract_available"] is True
    assert diag["linux_tools"] == {
        "xdotool": True,
        "playerctl": False,
        "wpctl": True,
        "pactl": False,
        "xclip": False,
        "wl-copy": True,
    }

