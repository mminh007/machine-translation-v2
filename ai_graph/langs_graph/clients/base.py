"""Protocol definitions for LLM and TTS clients."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from langs_graph.classifier.content_router import ContentCategory
from langs_graph.schemas import GrammarAuditSchema, PedagogySchema, ReplyCompanionSchema


class TutorLlmClient(Protocol):
    async def classify_category(self, text: str) -> ContentCategory: ...

    def stream_primary_reply(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> AsyncIterator[str]: ...

    async def analyze_grammar(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> GrammarAuditSchema: ...

    async def generate_reply_companion(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> ReplyCompanionSchema: ...

    async def generate_pedagogy(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> PedagogySchema: ...

    async def close(self) -> None: ...


class TtsClient(Protocol):
    async def synthesize(self, text: str) -> bytes | None: ...
    async def close(self) -> None: ...
