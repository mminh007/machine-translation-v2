"""Domain streaming events and TutorEngine protocol bridging Backend and ai_graph."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from app.services.audio_store import AudioStore


@dataclass(frozen=True)
class StatusEvent:
    state: Literal["READING", "THINKING", "ANALYZING"]
    label: str


@dataclass(frozen=True)
class BubbleDeltaEvent:
    message_id: str
    delta_text: str
    is_final: bool = False


@dataclass(frozen=True)
class TtsReadyEvent:
    message_id: str
    audio_key: str
    audio_url: str


@dataclass(frozen=True)
class CorrectionItem:
    original_text: str
    natural_text: str
    explanation_vi: str


@dataclass(frozen=True)
class PronunciationItem:
    word: str
    score: int
    level: Literal["green", "yellow", "red"]
    ipa: str


@dataclass(frozen=True)
class PedagogyEvent:
    message_id: str
    vietnamese_hint: str
    has_mistake: bool
    correction: CorrectionItem | None = None
    pronunciation_words: list[PronunciationItem] = field(default_factory=list)
    suggested_replies: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GuardrailBlockEvent:
    message_id: str
    standard_message: str
    category: str


TutorStreamEvent = (
    StatusEvent
    | BubbleDeltaEvent
    | TtsReadyEvent
    | PedagogyEvent
    | GuardrailBlockEvent
)


@dataclass(frozen=True)
class HistoryTurn:
    role: str
    content: str


SaveAudioCallback = Callable[[str, bytes], Awaitable[str]]


class TutorEngineProtocol(Protocol):
    def stream_text_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        cefr_level: str,
        history: list[HistoryTurn],
        save_audio: SaveAudioCallback,
    ) -> AsyncIterator[TutorStreamEvent]: ...


class FallbackStubTutorEngine:
    """Lightweight deterministic fallback engine used before ai_graph is attached."""

    async def stream_text_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        cefr_level: str,
        history: list[HistoryTurn],
        save_audio: SaveAudioCallback,
    ) -> AsyncIterator[TutorStreamEvent]:
        yield StatusEvent(state="READING", label="Reading...")
        yield StatusEvent(state="THINKING", label="Thinking...")
        reply = f"Got it! Let's practice English together: {user_text.strip()}"
        for token in reply.split(" "):
            yield BubbleDeltaEvent(message_id=message_id, delta_text=token + " ", is_final=False)
        yield BubbleDeltaEvent(message_id=message_id, delta_text="", is_final=True)

        audio_key = f"{message_id}.wav"
        wav_bytes = _build_silent_wav(duration_ms=250)
        audio_url = await save_audio(audio_key, wav_bytes)
        yield TtsReadyEvent(message_id=message_id, audio_key=audio_key, audio_url=audio_url)
        yield PedagogyEvent(
            message_id=message_id,
            vietnamese_hint="Được rồi! Hãy cùng luyện tiếng Anh nhé.",
            has_mistake=False,
            correction=None,
            suggested_replies=[
                "Can you help me translate a sentence?",
                "Let's talk about my weekend.",
            ],
        )


def make_audio_saver(audio_store: AudioStore, public_backend_url: str) -> SaveAudioCallback:
    base = public_backend_url.rstrip("/")

    async def _save(audio_key: str, audio_bytes: bytes) -> str:
        await audio_store.save_audio(audio_key, audio_bytes, content_type="audio/wav")
        return f"{base}/api/v1/media/{audio_key}"

    return _save


def _build_silent_wav(duration_ms: int = 250, sample_rate: int = 16000) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_ms / 1000)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()
