"""Tests for server/bridge.py security hardening."""

import asyncio
import json
import re
import types
from unittest.mock import MagicMock, patch

import pytest

import server.bridge as bridge_mod


class FakeWebSocket:
    def __init__(self, remote_address=("127.0.0.1", 54321)):
        self.remote_address = remote_address
        self.sent = []

    async def send(self, msg: str):
        self.sent.append(json.loads(msg))


@pytest.fixture
def isolated_bridge(tmp_path, monkeypatch):
    token_file = tmp_path / ".bridge_token"
    monkeypatch.setattr(bridge_mod, "TOKEN_FILE", token_file)
    b = bridge_mod.YumBridge(host="127.0.0.1", port=0)
    b.sent_unicast = []
    b.sent_broadcast = []
    monkeypatch.setattr(b, "send_to", lambda ws, payload: b.sent_unicast.append((ws, payload)))
    monkeypatch.setattr(b, "broadcast", lambda payload: b.sent_broadcast.append(payload))
    return b


def test_localhost_requires_valid_token(isolated_bridge):
    b = isolated_bridge
    ws = FakeWebSocket(("127.0.0.1", 50001))

    # Unauthenticated localhost client cannot send commands
    b._handle_client_message({"type": "TEXT_INPUT", "text": "hello"}, ws)
    assert b.text_input_queue.empty()

    # Wrong token is rejected
    b._handle_client_message({"type": "AUTH", "token": "wrong-token"}, ws)
    assert ws not in b.authenticated_clients
    assert b.sent_unicast == []

    # Valid token authenticates and unicasts AUTH_SUCCESS + INITIAL_STATE
    b._handle_client_message({"type": "AUTH", "token": b.auth_token}, ws)
    assert ws in b.authenticated_clients
    msg_types = [p["type"] for _, p in b.sent_unicast]
    assert "AUTH_SUCCESS" in msg_types
    assert "INITIAL_STATE" in msg_types
    assert all(target is ws for target, _ in b.sent_unicast)
    assert b.sent_broadcast == []

    # Now commands succeed
    b._handle_client_message({"type": "TEXT_INPUT", "text": "hello"}, ws)
    assert b.text_input_queue.get_nowait() == "hello"


def _origin_allowed(origin) -> bool:
    for entry in bridge_mod.ALLOWED_ORIGINS:
        if entry is None and origin is None:
            return True
        if isinstance(entry, str) and origin == entry:
            return True
        if isinstance(entry, re.Pattern) and isinstance(origin, str) and entry.match(origin):
            return True
    return False


@pytest.mark.parametrize("bad_origin", [
    "https://evil.example",
    "http://localhost:3000",
    "http://127.0.0.1:8080",
    "https://attacker.com/file://",
])
def test_origin_cswsh_rejection(bad_origin):
    assert not _origin_allowed(bad_origin)


@pytest.mark.parametrize("good_origin", [
    None,
    "",
    "null",
    "file://",
    "file:///C:/app/index.html",
])
def test_origin_allows_electron_and_non_browser(good_origin):
    assert _origin_allowed(good_origin)


def test_get_endpoints_unicast_only(isolated_bridge, monkeypatch):
    b = isolated_bridge
    ws_a = FakeWebSocket(("127.0.0.1", 50001))
    ws_b = FakeWebSocket(("127.0.0.1", 50002))
    b.authenticated_clients.update({ws_a, ws_b})

    # GET_TODOS
    fake_todo = types.SimpleNamespace(get_all_todos_data=lambda: [{"id": 1, "task": "test"}])
    monkeypatch.setitem(__import__("sys").modules, "tools.todo_tools", fake_todo)
    b._handle_client_message({"type": "GET_TODOS"}, ws_a)
    assert b.sent_unicast[-1][0] is ws_a
    assert b.sent_unicast[-1][1]["type"] == "TODOS_DATA"
    assert b.sent_broadcast == []

    # GET_MEMORIES
    fake_fact = types.SimpleNamespace(key="name", value="Alex", confidence=0.9, source="user", updated_at="now")
    fake_mem_store = types.SimpleNamespace(get_all_facts=lambda: [fake_fact])
    fake_mem_mod = types.SimpleNamespace(get_memory_store=lambda: fake_mem_store)
    monkeypatch.setitem(__import__("sys").modules, "memory", fake_mem_mod)
    b._handle_client_message({"type": "GET_MEMORIES"}, ws_a)
    assert b.sent_unicast[-1][0] is ws_a
    assert b.sent_unicast[-1][1]["type"] == "MEMORIES_DATA"
    assert b.sent_broadcast == []

    # GET_SETTINGS
    fake_rec = types.SimpleNamespace(get_available_microphones=lambda: [], _custom_input_device_idx=None)
    fake_tts = types.SimpleNamespace(get_voices_metadata=lambda: [], get_active_voice=lambda: "Aoede")
    fake_auto = types.SimpleNamespace(is_autostart_enabled=lambda: False)
    monkeypatch.setitem(__import__("sys").modules, "audio.recorder", fake_rec)
    monkeypatch.setitem(__import__("sys").modules, "audio.tts", fake_tts)
    monkeypatch.setitem(__import__("sys").modules, "setup_autostart", fake_auto)
    b._handle_client_message({"type": "GET_SETTINGS"}, ws_a)
    assert b.sent_unicast[-1][0] is ws_a
    assert b.sent_unicast[-1][1]["type"] == "SETTINGS_DATA"
    assert b.sent_broadcast == []


def test_set_voice_allowlist_blocks_env_injection(isolated_bridge, monkeypatch, tmp_path):
    b = isolated_bridge
    ws = FakeWebSocket()
    b.authenticated_clients.add(ws)

    set_calls = []
    fake_tts = types.SimpleNamespace(
        set_active_voice=lambda v: set_calls.append(v),
        VOICE_OPTIONS=[{"id": "bf_alice"}],
        EDGE_VOICE_OPTIONS=[{"id": "en-US-AriaNeural"}],
        GEMINI_VOICE_OPTIONS=[{"id": "Aoede"}],
    )
    monkeypatch.setitem(__import__("sys").modules, "audio.tts", fake_tts)

    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_TTS_VOICE=Aoede\n", encoding="utf-8")
    import config
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini_live")

    # Malicious newline / .env injection rejected
    b._handle_client_message({"type": "SET_VOICE", "voice": "Aoede\nGEMINI_API_KEY=hacked"}, ws)
    assert set_calls == []
    assert "hacked" not in env_file.read_text(encoding="utf-8")

    # Unknown voice not in allowlist rejected
    b._handle_client_message({"type": "SET_VOICE", "voice": "not_a_real_voice"}, ws)
    assert set_calls == []

    # Valid allowlisted voice accepted
    b._handle_client_message({"type": "SET_VOICE", "voice": "bf_alice"}, ws)
    assert set_calls == ["bf_alice"]
    assert "GEMINI_TTS_VOICE=bf_alice" in env_file.read_text(encoding="utf-8")
