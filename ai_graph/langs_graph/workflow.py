"""Directed Fast LangGraph + Parallel Fan-out Tutor Engine."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.services.tutor_engine import (
    BubbleDeltaEvent,
    CorrectionItem,
    GuardrailBlockEvent,
    HistoryTurn,
    PedagogyEvent,
    SaveAudioCallback,
    StatusEvent,
    TtsReadyEvent,
    TutorStreamEvent,
)
from langs_graph.classifier.content_router import (
    ContentCategory,
    classify_content_fast,
    make_route_decision,
)
from langs_graph.clients.base import TtsClient, TutorLlmClient
from langs_graph.clients.mock_client import MockDevAiClient
from langs_graph.clients.tts_client import KokoroTtsClient, MockTtsClient
from langs_graph.clients.vastai_client import VastAiVllmClient
from langs_graph.guardrails.input_guardrail import RemoteGuardrailClient, evaluate_input_rules
from langs_graph.guardrails.output_guardrail import OutputStreamGuard, is_safe_text
from langs_graph.guardrails.templates import STANDARD_BLOCK_MESSAGES
from langs_graph.memory.window import trim_history
from langs_graph.schemas import (
    CorrectionCardSchema,
    GrammarAuditSchema,
    PedagogySchema,
    ReplyCompanionSchema,
)


class TutorGraphState(TypedDict, total=False):
    user_text: str
    cefr_level: str
    raw_history: list[HistoryTurn]
    trimmed_history: list[dict[str, str]]
    blocked: bool
    block_category: str | None
    block_message: str | None
    category: ContentCategory


def build_routing_graph(
    *,
    llm_client: TutorLlmClient,
    remote_guardrail: RemoteGuardrailClient | None = None,
):
    """Build and compile the fast LangGraph routing pipeline (Guardrail -> 5-way Router -> Context)."""

    async def input_guardrail_node(state: TutorGraphState) -> dict:
        text = state["user_text"]
        decision = evaluate_input_rules(text)
        if not decision.allowed:
            return {
                "blocked": True,
                "block_category": decision.category,
                "block_message": decision.standard_message,
            }
        if remote_guardrail is not None:
            remote_decision = await remote_guardrail.check(text)
            if not remote_decision.allowed:
                return {
                    "blocked": True,
                    "block_category": remote_decision.category,
                    "block_message": remote_decision.standard_message,
                }
        return {"blocked": False, "block_category": None, "block_message": None}

    async def content_router_node(state: TutorGraphState) -> dict:
        text = state["user_text"]
        fast = classify_content_fast(text)
        if fast is None:
            category = await llm_client.classify_category(text)
            decision = make_route_decision(category)
        else:
            decision = fast

        if decision.should_block:
            return {
                "blocked": True,
                "category": decision.category,
                "block_category": decision.category.value,
                "block_message": decision.block_message,
            }
        return {
            "blocked": False,
            "category": decision.category,
        }

    async def prepare_context_node(state: TutorGraphState) -> dict:
        return {
            "trimmed_history": trim_history(state.get("raw_history", []), max_messages=8),
        }

    def _after_guardrail(state: TutorGraphState) -> str:
        return "blocked" if state.get("blocked") else "clean"

    def _after_router(state: TutorGraphState) -> str:
        return "blocked" if state.get("blocked") else "allowed"

    builder = StateGraph(TutorGraphState)
    builder.add_node("input_guardrail", input_guardrail_node)
    builder.add_node("content_router", content_router_node)
    builder.add_node("prepare_context", prepare_context_node)

    builder.add_edge(START, "input_guardrail")
    builder.add_conditional_edges(
        "input_guardrail",
        _after_guardrail,
        {"blocked": END, "clean": "content_router"},
    )
    builder.add_conditional_edges(
        "content_router",
        _after_router,
        {"blocked": END, "allowed": "prepare_context"},
    )
    builder.add_edge("prepare_context", END)
    return builder.compile()


class LangsTutorEngine:
    """Implements Backend TutorEngineProtocol using Fast LangGraph + parallel streaming."""

    def __init__(
        self,
        *,
        llm_client: TutorLlmClient,
        tts_client: TtsClient,
        remote_guardrail: RemoteGuardrailClient | None = None,
    ) -> None:
        self._llm = llm_client
        self._tts = tts_client
        self._remote_guardrail = remote_guardrail
        self._graph = build_routing_graph(
            llm_client=llm_client,
            remote_guardrail=remote_guardrail,
        )

    @classmethod
    def from_settings(
        cls,
        *,
        ai_provider: str,
        vllm_base_url: str,
        vllm_api_key: str,
        model_name: str,
        guardrail_url: str = "",
        tts_url: str = "",
    ) -> LangsTutorEngine:
        if ai_provider.strip().lower() == "vastai":
            llm: TutorLlmClient = VastAiVllmClient(
                base_url=vllm_base_url,
                api_key=vllm_api_key,
                model_name=model_name,
            )
            tts: TtsClient = KokoroTtsClient(tts_url) if tts_url.strip() else MockTtsClient()
            remote_guard = RemoteGuardrailClient(guardrail_url) if guardrail_url.strip() else None
            return cls(llm_client=llm, tts_client=tts, remote_guardrail=remote_guard)

        return cls(
            llm_client=MockDevAiClient(),
            tts_client=MockTtsClient(),
            remote_guardrail=None,
        )

    async def stream_text_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        cefr_level: str,
        history: Sequence[HistoryTurn],
        save_audio: SaveAudioCallback,
    ) -> AsyncIterator[TutorStreamEvent]:
        yield StatusEvent(state="READING", label="Reading...")

        route_state = await self._graph.ainvoke(
            {
                "user_text": user_text,
                "cefr_level": cefr_level,
                "raw_history": list(history),
            }
        )

        if route_state.get("blocked"):
            yield GuardrailBlockEvent(
                message_id=message_id,
                standard_message=route_state.get("block_message")
                or STANDARD_BLOCK_MESSAGES["NSFW_TOXIC_UNSAFE"],
                category=route_state.get("block_category") or "GUARDRAIL_BLOCK",
            )
            return

        category = route_state.get("category") or ContentCategory.DAILY_TALK
        trimmed_history = route_state.get("trimmed_history", [])

        yield StatusEvent(state="THINKING", label="Thinking...")

        # Stage 1: Dedicate 100% GPU priority to streaming the primary reply
        guard = OutputStreamGuard()
        try:
            async for delta in self._llm.stream_primary_reply(
                user_text=user_text,
                category=category,
                cefr_level=cefr_level,
                history=trimmed_history,
            ):
                if not guard.feed(delta):
                    yield GuardrailBlockEvent(
                        message_id=message_id,
                        standard_message=guard.block_message,
                        category=guard.block_category,
                    )
                    return
                yield BubbleDeltaEvent(message_id=message_id, delta_text=delta, is_final=False)

            yield BubbleDeltaEvent(message_id=message_id, delta_text="", is_final=True)
        except Exception:
            yield BubbleDeltaEvent(message_id=message_id, delta_text="", is_final=True)
            return

        full_reply = guard.accumulated_text.strip()
        if not full_reply:
            return

        # Stage 2: Concurrent post-reply fan-out (CPU TTS || GPU Grammar Auditor || GPU Reply Companion)
        stage2_queue: asyncio.Queue[TutorStreamEvent | None] = asyncio.Queue()

        async def _run_tts() -> None:
            try:
                wav_bytes = await self._tts.synthesize(full_reply)
                if wav_bytes:
                    audio_key = f"{message_id}.wav"
                    audio_url = await save_audio(audio_key, wav_bytes)
                    await stage2_queue.put(
                        TtsReadyEvent(
                            message_id=message_id,
                            audio_key=audio_key,
                            audio_url=audio_url,
                        )
                    )
            except Exception:
                return

        async def _run_pedagogy() -> None:
            try:
                has_specialists = hasattr(self._llm, "analyze_grammar") and hasattr(
                    self._llm, "generate_reply_companion"
                )
                if has_specialists:
                    grammar_res, companion_res = await asyncio.gather(
                        self._llm.analyze_grammar(
                            user_text=user_text,
                            category=category,
                            cefr_level=cefr_level,
                            history=trimmed_history,
                        ),
                        self._llm.generate_reply_companion(
                            user_text=user_text,
                            assistant_reply=full_reply,
                            category=category,
                            cefr_level=cefr_level,
                            history=trimmed_history,
                        ),
                        return_exceptions=True,
                    )
                    if isinstance(grammar_res, BaseException) and isinstance(
                        companion_res, BaseException
                    ):
                        return
                    grammar = (
                        GrammarAuditSchema(has_mistake=False, correction_card=None)
                        if isinstance(grammar_res, BaseException)
                        else grammar_res
                    )
                    companion = (
                        ReplyCompanionSchema(vietnamese_hint="", suggested_replies=[])
                        if isinstance(companion_res, BaseException)
                        else companion_res
                    )
                    pedagogy = PedagogySchema(
                        vietnamese_hint=companion.vietnamese_hint,
                        has_mistake=grammar.has_mistake,
                        correction_card=grammar.correction_card,
                        suggested_replies=companion.suggested_replies,
                    )
                else:
                    pedagogy = await self._llm.generate_pedagogy(
                        user_text=user_text,
                        assistant_reply=full_reply,
                        category=category,
                        cefr_level=cefr_level,
                        history=trimmed_history,
                    )

                sanitized = _sanitize_pedagogy(pedagogy)
                correction = (
                    CorrectionItem(
                        original_text=sanitized.correction_card.original_text,
                        natural_text=sanitized.correction_card.natural_text,
                        explanation_vi=sanitized.correction_card.explanation_vi,
                    )
                    if sanitized.correction_card is not None
                    else None
                )
                await stage2_queue.put(
                    PedagogyEvent(
                        message_id=message_id,
                        vietnamese_hint=sanitized.vietnamese_hint,
                        has_mistake=sanitized.has_mistake and correction is not None,
                        correction=correction,
                        suggested_replies=list(sanitized.suggested_replies[:3]),
                    )
                )
            except Exception:
                return

        async def _stage2_supervisor() -> None:
            tts_task = asyncio.create_task(_run_tts())
            ped_task = asyncio.create_task(_run_pedagogy())
            try:
                await asyncio.gather(tts_task, ped_task, return_exceptions=True)
            except asyncio.CancelledError:
                for t in (tts_task, ped_task):
                    if not t.done():
                        t.cancel()
                await asyncio.gather(tts_task, ped_task, return_exceptions=True)
                raise
            finally:
                await stage2_queue.put(None)

        supervisor_task = asyncio.create_task(_stage2_supervisor())
        try:
            while True:
                item = await stage2_queue.get()
                if item is None:
                    break
                yield item
        finally:
            if not supervisor_task.done():
                supervisor_task.cancel()
            await asyncio.gather(supervisor_task, return_exceptions=True)

    async def close(self) -> None:
        await self._llm.close()
        await self._tts.close()
        if self._remote_guardrail is not None:
            await self._remote_guardrail.close()


def _sanitize_pedagogy(schema: PedagogySchema) -> PedagogySchema:
    hint = schema.vietnamese_hint.strip() if is_safe_text(schema.vietnamese_hint) else ""
    safe_replies = [
        cleaned
        for r in schema.suggested_replies
        if (cleaned := r.strip()) and is_safe_text(cleaned)
    ][:3]
    card = schema.correction_card if schema.has_mistake else None
    if card is not None:
        orig = card.original_text.strip()
        nat = card.natural_text.strip()
        expl = card.explanation_vi.strip()
        if (
            not (orig and nat and expl)
            or orig == nat
            or not (is_safe_text(orig) and is_safe_text(nat) and is_safe_text(expl))
        ):
            card = None
        else:
            card = CorrectionCardSchema(
                original_text=orig,
                natural_text=nat,
                explanation_vi=expl,
            )
    return PedagogySchema(
        vietnamese_hint=hint,
        has_mistake=card is not None,
        correction_card=card,
        suggested_replies=safe_replies,
    )
