"""Persistent HTTP/2 vLLM OpenAI-compatible client for Vast.ai RTX 3090 (14B-AWQ)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
from openai import AsyncOpenAI

from langs_graph.classifier.content_router import ContentCategory
from langs_graph.schemas import PedagogySchema

_ROUTER_SYSTEM_PROMPT = (
    "Classify the user's message into exactly one category: "
    "TRANSLATE, DAILY_TALK, LANGUAGE_QA, OFF_TOPIC_TASK, or SENSITIVE_TOPIC. "
    "Use TRANSLATE for requests to translate or express phrases in English/Vietnamese. "
    "Use DAILY_TALK for normal English conversation on everyday topics. "
    "Use LANGUAGE_QA for English grammar or vocabulary questions. "
    "Use OFF_TOPIC_TASK for programming, math, or non-language tasks. "
    "Use SENSITIVE_TOPIC for partisan politics, medical prescriptions, or legal advice."
)

_REPLY_SYSTEM_PROMPT = (
    "You are a friendly, concise English tutor for a Vietnamese learner (CEFR {cefr_level}). "
    "Category: {category}. "
    "If TRANSLATE: provide the natural English translation cleanly (plain text, no markdown). "
    "If DAILY_TALK: reply naturally in 1-3 short English sentences and ask one engaging follow-up question. "
    "If LANGUAGE_QA: give a brief, clear English explanation with 1 short example. "
    "Keep sentences clean for speech synthesis (no markdown, no code blocks, no bullet lists)."
)

_PEDAGOGY_SYSTEM_PROMPT = (
    "Analyze the learner's latest message for an English learning UI. "
    "Return JSON matching the schema with: "
    "(1) vietnamese_hint: natural Vietnamese translation of the assistant reply; "
    "(2) has_mistake: true if the learner's English had grammar/naturalness mistakes (false for pure Vietnamese translation inputs); "
    "(3) correction_card: original_text, natural_text, explanation_vi (null if has_mistake is false); "
    "(4) suggested_replies: 2 or 3 short natural English responses the learner can say next."
)


class VastAiVllmClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model_name: str,
    ) -> None:
        self._model = model_name
        self._http_client = httpx.AsyncClient(
            http2=True,
            timeout=httpx.Timeout(30.0, connect=5.0),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )
        self._client = AsyncOpenAI(
            base_url=base_url.rstrip("/"),
            api_key=api_key or "EMPTY",
            http_client=self._http_client,
        )

    async def classify_category(self, text: str) -> ContentCategory:
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
            temperature=0.0,
            max_tokens=16,
            extra_body={"guided_choice": [c.value for c in ContentCategory]},
        )
        raw = (resp.choices[0].message.content or "DAILY_TALK").strip().upper()
        try:
            return ContentCategory(raw)
        except ValueError:
            return ContentCategory.DAILY_TALK

    async def stream_primary_reply(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> AsyncIterator[str]:
        sys_prompt = _REPLY_SYSTEM_PROMPT.format(cefr_level=cefr_level, category=category.value)
        messages = [{"role": "system", "content": sys_prompt}, *history, {"role": "user", "content": user_text}]
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            temperature=0.4,
            max_tokens=220,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta

    async def generate_pedagogy(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> PedagogySchema:
        prompt = (
            f"Category: {category.value}\n"
            f"Learner CEFR: {cefr_level}\n"
            f"Learner message: {user_text}\n"
            f"Assistant reply: {assistant_reply}\n"
        )
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _PEDAGOGY_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=360,
            extra_body={"guided_json": PedagogySchema.model_json_schema()},
        )
        raw = resp.choices[0].message.content or "{}"
        return PedagogySchema.model_validate_json(raw)

    async def close(self) -> None:
        await self._http_client.aclose()
