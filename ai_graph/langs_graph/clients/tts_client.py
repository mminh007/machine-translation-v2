"""Kokoro-82M HTTP TTS client and offline mock WAV generator."""

from __future__ import annotations

import io
import math
import struct
import wave

import httpx


def generate_mock_wav(duration_ms: int = 260, sample_rate: int = 16000) -> bytes:
    """Create a brief soft-enveloped 16kHz mono PCM WAV sample for offline verification."""
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_ms / 1000)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            env = math.sin(math.pi * i / max(1, n_frames - 1))
            sample = int(1200 * env * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class MockTtsClient:
    async def synthesize(self, text: str) -> bytes | None:
        if not text.strip():
            return None
        return generate_mock_wav()

    async def close(self) -> None:
        return None


class KokoroTtsClient:
    """Async HTTP client for OpenAI-compatible TTS deployed on Vast.ai (VieNeu-TTS / Kokoro)."""

    def __init__(
        self,
        endpoint_url: str,
        voice: str = "af_heart",
        timeout: float = 15.0,
    ) -> None:
        self._endpoint_url = endpoint_url.strip()
        self._voice = voice
        self._client = httpx.AsyncClient(timeout=timeout)

    async def synthesize(self, text: str) -> bytes | None:
        cleaned = (text or "").strip()
        if not cleaned or not self._endpoint_url:
            return None
        try:
            resp = await self._client.post(
                self._endpoint_url,
                json={
                    "model": "kokoro",
                    "input": cleaned,
                    "voice": self._voice,
                    "response_format": "wav",
                },
            )
            if resp.status_code == 200 and resp.content:
                return resp.content
        except Exception:
            return None
        return None

    async def close(self) -> None:
        await self._client.aclose()
