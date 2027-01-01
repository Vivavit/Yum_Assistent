"""Tests for llm/live_session.py, audio/stt.py, audio/tts.py, audio/recorder.py."""

import ast
import asyncio
import base64
import json
import types
import wave
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

import llm.live_session as live_mod


def test_live_session_mic_gate_no_per_chunk_drift(monkeypatch):
    """Enqueuing N audio chunks advances _speaking_audio_until by total duration only (no +0.35s/chunk drift)."""
    sess = live_mod.GeminiLiveCall(play_audio=True)
    sess._start_playback_worker = lambda: None
    sess._playback_queue = MagicMock()

    fake_now = 100.0
    monkeypatch.setattr(live_mod.time, "monotonic", lambda: fake_now)

    # 24 kHz int16 mono -> 48,000 bytes/sec; 4,800 bytes = 0.1s per chunk
    chunk_01s = b"\x00" * 4800
    for _ in range(10):
        sess._enqueue_audio(chunk_01s)

    # 10 chunks of 0.1s = 1.0s total (NOT 10 * (0.1 + 0.35) = 4.5s!)
    expected = fake_now + 1.0
    assert sess._speaking_audio_until == pytest.approx(expected, abs=0.01)


def test_live_audio_sender_blocks_speaker_echo_while_speaking(monkeypatch):
    """While Yum is speaking, speaker-level mic audio (< _BARGE_IN_RAW_RMS) is sent as silence, not echoed."""
    import numpy as np

    sess = live_mod.GeminiLiveCall(play_audio=True)
    sess._mic_enabled = True
    sess._call_gen = 1
    sess._speaking_audio_until = 200.0
    monkeypatch.setattr(live_mod.time, "monotonic", lambda: 100.0)

    sent = []

    class FakeSession:
        async def send_realtime_input(self, audio=None, **kwargs):
            sent.append(audio.data)
            sess._stop_requested = True

    fake_types = types.SimpleNamespace(Blob=lambda data, mime_type: types.SimpleNamespace(data=data, mime_type=mime_type))

    async def _run():
        q = asyncio.Queue()
        # Speaker-echo level (~0.08 raw RMS) — previously bypassed gate after 3.5x tanh boost
        echo_samples = (np.ones(1600, dtype=np.float32) * 0.08 * 32767).astype(np.int16).tobytes()
        q.put_nowait(echo_samples)
        await sess._audio_sender(FakeSession(), fake_types, 1, q)

    asyncio.run(_run())
    assert len(sent) == 1
    assert sent[0] == b"\x00" * (1600 * 2)


def test_live_session_max_tool_rounds_returns_error_function_response(monkeypatch):
    """When over_limit=True, _run_tool_batch returns an error FunctionResponse without calling _exec_tool."""
    sess = live_mod.GeminiLiveCall(play_audio=False)
    called_exec = []
    monkeypatch.setattr(live_mod, "_exec_tool", lambda fc: called_exec.append(fc))

    sent_responses = []

    class FakeSession:
        async def send_tool_response(self, function_responses):
            sent_responses.extend(function_responses)

    class FakeFunctionResponse:
        def __init__(self, id, name, response):
            self.id = id
            self.name = name
            self.response = response

    fake_types = types.SimpleNamespace(FunctionResponse=FakeFunctionResponse)
    fc = types.SimpleNamespace(id="call-99", name="web_search", args={"query": "test"})

    asyncio.run(sess._run_tool_batch(FakeSession(), fake_types, [fc], over_limit=True))

    assert called_exec == []
    assert len(sent_responses) == 1
    resp = sent_responses[0]
    assert resp.id == "call-99"
    assert resp.name == "web_search"
    payload = json.loads(resp.response["result"])
    assert payload["success"] is False
    assert "exceeded" in payload["error"].lower()


def test_audio_stt_gemini_uses_header_not_query_param(monkeypatch, tmp_path):
    import audio.stt as stt_mod

    wav_file = tmp_path / "sample.wav"
    with wave.open(str(wav_file), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x01\x02" * 1600)

    captured = {}

    class FakeResp:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "hello world"}]}}]}

    def fake_post(url, headers=None, json=None, timeout=None, **kwargs):
        captured["url"] = url
        captured["headers"] = headers or {}
        return FakeResp()

    monkeypatch.setattr(stt_mod, "GEMINI_API_KEY", "AIzaFakeTestKey1234567890123456789012")
    monkeypatch.setattr(stt_mod.requests, "post", fake_post)

    text = stt_mod._transcribe_with_gemini(wav_file)
    assert text == "hello world"
    assert "?key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "AIzaFakeTestKey1234567890123456789012"


def test_audio_tts_gemini_uses_header_not_query_param(monkeypatch):
    import audio.tts as tts_mod

    captured = {}
    fake_pcm = base64.b64encode(b"\x00\x01" * 100).decode("ascii")

    class FakeResp:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{"inlineData": {"data": fake_pcm, "mimeType": "audio/L16;rate=24000"}}]
                    }
                }]
            }

    def fake_post(url, headers=None, json=None, timeout=None, **kwargs):
        captured["url"] = url
        captured["headers"] = headers or {}
        return FakeResp()

    monkeypatch.setattr(tts_mod, "GEMINI_API_KEY", "AIzaFakeTestKey1234567890123456789012")
    monkeypatch.setattr(requests, "post", fake_post)

    audio_arr, sr = tts_mod._synthesize_gemini("Hello", "Aoede")
    assert sr == 24000
    assert len(audio_arr) == 100
    assert "?key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "AIzaFakeTestKey1234567890123456789012"


def test_audio_stt_allows_bye_and_thank_you():
    import audio.stt as stt_mod

    assert "bye" not in stt_mod.HALLUCINATED_PATTERNS
    assert "thank you" not in stt_mod.HALLUCINATED_PATTERNS


def test_dead_live_client_removed_and_no_sd_terminate_call():
    root = Path(__file__).resolve().parent.parent
    assert not (root / "llm" / "live_client.py").exists()
    recorder_src = (root / "audio" / "recorder.py").read_text(encoding="utf-8")
    tree = ast.parse(recorder_src)
    calls = [
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    ]
    assert "_terminate" not in calls
