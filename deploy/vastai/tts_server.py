"""OpenAI-compatible bilingual (Vietnamese + English) TTS server using VieNeu-TTS."""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

logger = logging.getLogger(__name__)
LEGACY_FALLBACK_VOICES = frozenset({"", "af_heart", "default"})


class SpeechRequest(BaseModel):
    input: str | None = None
    text: str | None = None
    model: str = "vieneu-tts"
    voice: str | None = None
    response_format: str = "wav"


def _resolve_voice(voice: str | None) -> str | None:
    if voice is None:
        return None
    cleaned = voice.strip()
    if cleaned.lower() in LEGACY_FALLBACK_VOICES:
        return None
    return cleaned


def _load_default_engine() -> Any:
    try:
        from vieneu import Vieneu
    except ImportError as exc:
        raise RuntimeError(
            "vieneu package is not installed. Run start_tts.sh to bootstrap /root/tts-venv."
        ) from exc

    mode = os.getenv("TTS_MODE", "").strip()
    return Vieneu(mode=mode) if mode else Vieneu()


def _synthesize_wav(engine: Any, text: str, voice: str | None) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        audio = engine.infer(text=text) if voice is None else engine.infer(text=text, voice=voice)
        engine.save(audio, str(tmp_path))
        return tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def create_app(engine: Any | None = None) -> FastAPI:
    app = FastAPI(title="Langs Bilingual TTS (VieNeu-TTS)", version="1.0.0")
    lock = asyncio.Lock()
    state: dict[str, Any] = {"engine": engine}

    def _get_engine() -> Any:
        if state["engine"] is None:
            state["engine"] = _load_default_engine()
        return state["engine"]

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "engine": "vieneu-tts"}

    @app.get("/v1/models")
    async def list_models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {"id": "vieneu-tts", "object": "model"},
                {"id": "kokoro", "object": "model"},
            ],
        }

    @app.post("/v1/audio/speech")
    async def create_speech(payload: SpeechRequest) -> Response:
        raw_text = payload.input if payload.input is not None else payload.text
        cleaned = (raw_text or "").strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="input text must not be empty")

        voice = _resolve_voice(payload.voice)
        try:
            async with lock:
                active_engine = await asyncio.to_thread(_get_engine)
                wav_bytes = await asyncio.to_thread(_synthesize_wav, active_engine, cleaned, voice)
        except Exception as exc:
            logger.exception("TTS synthesis failed")
            raise HTTPException(status_code=500, detail=f"TTS synthesis failed: {exc}") from exc

        return Response(content=wav_bytes, media_type="audio/wav")

    return app


app = create_app()
