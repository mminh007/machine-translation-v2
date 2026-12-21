"""Unit tests for the bilingual VieNeu-TTS FastAPI server and KokoroTtsClient."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import httpx
import pytest

from langs_graph.clients.tts_client import KokoroTtsClient, generate_mock_wav

TTS_SERVER_PATH = Path(__file__).resolve().parents[2] / "deploy" / "vastai" / "tts_server.py"


def _load_tts_server_module():
    spec = importlib.util.spec_from_file_location("vastai_tts_server", TTS_SERVER_PATH)
    assert spec is not None and spec.loader is not None, f"Missing {TTS_SERVER_PATH}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeVieneuEngine:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def infer(self, text: str, voice: str | None = None) -> bytes:
        self.calls.append((text, voice))
        return generate_mock_wav()

    def save(self, audio: bytes, path: str) -> None:
        Path(path).write_bytes(audio)


class _FailingSaveEngine:
    def __init__(self) -> None:
        self.last_path: str | None = None

    def infer(self, text: str, voice: str | None = None) -> bytes:
        return b"dummy"

    def save(self, audio: bytes, path: str) -> None:
        self.last_path = path
        Path(path).write_bytes(b"partial")
        raise RuntimeError("boom")


@pytest.mark.asyncio
async def test_health_and_models_endpoints():
    mod = _load_tts_server_module()
    app = mod.create_app(engine=_FakeVieneuEngine())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "engine": "vieneu-tts"}

        models = await client.get("/v1/models")
        assert models.status_code == 200
        model_ids = {item["id"] for item in models.json()["data"]}
        assert {"vieneu-tts", "kokoro"}.issubset(model_ids)


@pytest.mark.asyncio
async def test_speech_bilingual_and_legacy_af_heart_fallback():
    mod = _load_tts_server_module()
    engine = _FakeVieneuEngine()
    app = mod.create_app(engine=engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.post(
            "/v1/audio/speech",
            json={
                "model": "kokoro",
                "input": "Xin chào! Let's practice English.",
                "voice": "af_heart",
                "response_format": "wav",
            },
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("audio/wav")
        assert resp.content.startswith(b"RIFF")
        assert engine.calls == [("Xin chào! Let's practice English.", None)]


@pytest.mark.asyncio
async def test_speech_accepts_text_field_and_custom_voice():
    mod = _load_tts_server_module()
    engine = _FakeVieneuEngine()
    app = mod.create_app(engine=engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.post(
            "/v1/audio/speech",
            json={"text": "Hello world", "voice": "Binh"},
        )
        assert resp.status_code == 200
        assert engine.calls == [("Hello world", "Binh")]


@pytest.mark.asyncio
async def test_speech_rejects_empty_input():
    mod = _load_tts_server_module()
    engine = _FakeVieneuEngine()
    app = mod.create_app(engine=engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        resp = await client.post("/v1/audio/speech", json={"input": "   "})
        assert resp.status_code == 400
        assert engine.calls == []


@pytest.mark.asyncio
async def test_speech_engine_error_returns_500_and_cleans_temp_file(caplog: pytest.LogCaptureFixture):
    mod = _load_tts_server_module()
    engine = _FailingSaveEngine()
    app = mod.create_app(engine=engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        with caplog.at_level("ERROR"):
            resp = await client.post("/v1/audio/speech", json={"input": "Xin chào"})
        assert resp.status_code == 500
        assert engine.last_path is not None
        assert not Path(engine.last_path).exists()
        assert any("TTS synthesis failed" in rec.message for rec in caplog.records)


@pytest.mark.asyncio
async def test_kokoro_tts_client_default_timeout_and_vieneu_compat():
    mod = _load_tts_server_module()
    engine = _FakeVieneuEngine()
    app = mod.create_app(engine=engine)

    tts_client = KokoroTtsClient("http://testserver/v1/audio/speech")
    try:
        assert tts_client._client.timeout.read == 15.0
        await tts_client._client.aclose()
        tts_client._client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            timeout=15.0,
        )
        wav = await tts_client.synthesize("Xin chào, hello!")
        assert wav is not None
        assert wav.startswith(b"RIFF")
        assert engine.calls == [("Xin chào, hello!", None)]
    finally:
        await tts_client.close()
