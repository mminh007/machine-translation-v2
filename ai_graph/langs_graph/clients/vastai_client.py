"""Persistent HTTP/2 (when h2 is installed) vLLM OpenAI-compatible client for Vast.ai RTX 3090 (14B-AWQ)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import importlib.util

import httpx
from openai import AsyncOpenAI

from langs_graph.classifier.content_router import (
    ContentCategory,
    is_pure_vietnamese_translate_request,
)
from langs_graph.schemas import (
    CorrectionCardSchema,
    GrammarAuditSchema,
    PedagogySchema,
    ReplyCompanionSchema,
)

_HAS_H2 = importlib.util.find_spec("h2") is not None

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

_GRAMMAR_AUDIT_SYSTEM_PROMPT = (
    "You are a strict, accurate English grammar and naturalness auditor for a Vietnamese learner. "
    "Evaluate ONLY the learner's latest message in the context of the recent conversation turns. "
    "Return JSON matching the schema in exact field order: "
    "(1) diagnosis_note: 1 concise sentence analyzing verb tense/aspect, subject-verb agreement, articles/prepositions, word order, and collocation; "
    "(2) has_mistake: true ONLY if the learner's English contains a genuine grammatical, word-choice, or naturalness error. "
    "Set has_mistake to false for: already natural English, valid conversational ellipsis/short answers to the tutor's preceding question, "
    "quoted Vietnamese source phrases, or minor chat capitalization/trailing-period omissions; "
    "(3) correction_card: when has_mistake is true, provide original_text (the learner's English text), natural_text (the corrected, natural English sentence), "
    "and explanation_vi (concise, accurate Vietnamese explanation of the grammatical rule); set null when has_mistake is false."
)

_REPLY_COMPANION_SYSTEM_PROMPT = (
    "You generate learning aids for an English tutoring UI AFTER the AI Tutor has replied. "
    "Return JSON matching the schema with: "
    "(1) vietnamese_hint: accurate, natural Vietnamese translation of ONLY the Assistant reply (preserving any follow-up question at the end); "
    "(2) suggested_replies: 2 or 3 short, grammatically accurate English responses written strictly from the LEARNER'S first-person perspective "
    "(e.g., 'I prefer...', 'Usually I...', 'Could you give another example?') that directly answer or follow up on the Assistant reply at the learner's CEFR level. "
    "NEVER write from the tutor's perspective (never start with 'Sure, I can...', 'Let me explain...', 'Great job!', etc.)."
)


def _format_history(history: list[dict[str, str]]) -> str:
    if not history:
        return "(no prior turns)"
    lines: list[str] = []
    for turn in history[-8:]:
        role_label = "Tutor" if turn.get("role") == "assistant" else "Learner"
        content = (turn.get("content") or "").strip()
        if content:
            lines.append(f"{role_label}: {content}")
    return "\n".join(lines) if lines else "(no prior turns)"


def _normalize_grammar_audit(audit: GrammarAuditSchema) -> GrammarAuditSchema:
    card = audit.correction_card
    if not audit.has_mistake or card is None:
        return GrammarAuditSchema(
            diagnosis_note=audit.diagnosis_note,
            has_mistake=False,
            correction_card=None,
        )
    orig = card.original_text.strip()
    nat = card.natural_text.strip()
    expl = card.explanation_vi.strip()
    if not (orig and nat and expl) or orig == nat:
        return GrammarAuditSchema(
            diagnosis_note=audit.diagnosis_note,
            has_mistake=False,
            correction_card=None,
        )
    return GrammarAuditSchema(
        diagnosis_note=audit.diagnosis_note.strip(),
        has_mistake=True,
        correction_card=CorrectionCardSchema(
            original_text=orig,
            natural_text=nat,
            explanation_vi=expl,
        ),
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
            http2=_HAS_H2,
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

    async def analyze_grammar(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> GrammarAuditSchema:
        if is_pure_vietnamese_translate_request(user_text, category):
            return GrammarAuditSchema(
                diagnosis_note="Pure Vietnamese translation request; skip English grammar audit.",
                has_mistake=False,
                correction_card=None,
            )

        prompt = (
            f"Category: {category.value}\n"
            f"Learner CEFR: {cefr_level}\n"
            f"Recent conversation:\n{_format_history(history)}\n\n"
            f"Learner's latest message: {user_text}\n"
        )
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _GRAMMAR_AUDIT_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.0,
            max_tokens=384,
            extra_body={"guided_json": GrammarAuditSchema.model_json_schema()},
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = GrammarAuditSchema.model_validate_json(raw)
        return _normalize_grammar_audit(parsed)

    async def generate_reply_companion(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> ReplyCompanionSchema:
        cleaned_reply = (assistant_reply or "").strip()
        if not cleaned_reply:
            return ReplyCompanionSchema(vietnamese_hint="", suggested_replies=[])

        prompt = (
            f"Category: {category.value}\n"
            f"Learner CEFR: {cefr_level}\n"
            f"Recent conversation:\n{_format_history(history)}\n\n"
            f"Learner's latest message: {user_text}\n"
            f"Assistant reply: {cleaned_reply}\n"
        )
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": _REPLY_COMPANION_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=450,
            extra_body={"guided_json": ReplyCompanionSchema.model_json_schema()},
        )
        raw = resp.choices[0].message.content or "{}"
        return ReplyCompanionSchema.model_validate_json(raw)

    async def generate_pedagogy(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> PedagogySchema:
        grammar, companion = await asyncio.gather(
            self.analyze_grammar(
                user_text=user_text,
                category=category,
                cefr_level=cefr_level,
                history=history,
            ),
            self.generate_reply_companion(
                user_text=user_text,
                assistant_reply=assistant_reply,
                category=category,
                cefr_level=cefr_level,
                history=history,
            ),
        )
        return PedagogySchema(
            vietnamese_hint=companion.vietnamese_hint,
            has_mistake=grammar.has_mistake,
            correction_card=grammar.correction_card,
            suggested_replies=companion.suggested_replies,
        )

    async def close(self) -> None:
        await self._http_client.aclose()
