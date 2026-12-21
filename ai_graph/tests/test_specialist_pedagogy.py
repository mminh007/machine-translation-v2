"""Tests for staged specialist pedagogy schemas, LLM clients, and workflow orchestration (BUG-003 / feat-06)."""

from __future__ import annotations

from types import SimpleNamespace
import pytest

from langs_graph.classifier.content_router import (
    ContentCategory,
    is_pure_vietnamese_translate_request,
)
from langs_graph.clients.mock_client import MockDevAiClient
from langs_graph.clients.vastai_client import VastAiVllmClient
from langs_graph.schemas import (
    GrammarAuditSchema,
    ReplyCompanionSchema,
)


def _fake_chat_completion(json_text: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json_text))]
    )


def test_schema_field_order_puts_diagnosis_note_before_has_mistake():
    grammar_keys = list(GrammarAuditSchema.model_json_schema()["properties"].keys())
    assert grammar_keys == ["diagnosis_note", "has_mistake", "correction_card"]

    companion_keys = list(ReplyCompanionSchema.model_json_schema()["properties"].keys())
    assert companion_keys == ["vietnamese_hint", "suggested_replies"]


def test_pure_vietnamese_translate_skips_grammar_but_english_carrier_audits():
    assert (
        is_pure_vietnamese_translate_request(
            "Dịch sang tiếng Anh: Tôi bị trễ xe buýt",
            ContentCategory.TRANSLATE,
        )
        is True
    )
    assert (
        is_pure_vietnamese_translate_request(
            "Trễ xe buýt tiếng Anh nói sao?",
            ContentCategory.TRANSLATE,
        )
        is True
    )
    assert (
        is_pure_vietnamese_translate_request(
            "How do you says 'trễ xe buýt' in English?",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "Can you translate 'xin chào' into English?",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "Translate into Vietnamese: Yesterday I go to school",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "Yesterday I go to coffee shop",
            ContentCategory.DAILY_TALK,
        )
        is False
    )


@pytest.mark.asyncio
async def test_mock_client_reply_companion_short_circuits_on_empty_assistant_reply():
    client = MockDevAiClient()
    res = await client.generate_reply_companion(
        user_text="Do you prefer books or videos?",
        assistant_reply="   ",
        category=ContentCategory.DAILY_TALK,
        cefr_level="A2",
        history=[],
    )
    assert res.vietnamese_hint == ""
    assert res.suggested_replies == []
    assert client.llm_call_count == 0

    merged = await client.generate_pedagogy(
        user_text="I like reading books.",
        assistant_reply="",
        category=ContentCategory.DAILY_TALK,
        cefr_level="A2",
        history=[],
    )
    assert merged.vietnamese_hint == ""
    assert merged.suggested_replies == []


@pytest.mark.asyncio
async def test_mock_client_pure_vietnamese_translate_skips_analyze_grammar_at_zero_cost():
    client = MockDevAiClient()
    vi_audit = await client.analyze_grammar(
        user_text="Dịch sang tiếng Anh: Tôi bị trễ xe buýt",
        category=ContentCategory.TRANSLATE,
        cefr_level="A2",
        history=[],
    )
    assert vi_audit.has_mistake is False
    assert vi_audit.correction_card is None
    assert client.llm_call_count == 0

    en_carrier_audit = await client.analyze_grammar(
        user_text="How do you says 'trễ xe buýt' in English?",
        category=ContentCategory.TRANSLATE,
        cefr_level="A2",
        history=[],
    )
    assert client.llm_call_count == 1
    assert en_carrier_audit.has_mistake is True
    assert en_carrier_audit.correction_card is not None
    assert "how do you say" in en_carrier_audit.correction_card.natural_text.lower()


@pytest.mark.asyncio
async def test_vastai_client_instantiates_without_h2_and_passes_history_and_full_reply():
    client = VastAiVllmClient(
        base_url="http://127.0.0.1:8001/v1",
        api_key="EMPTY",
        model_name="Qwen/Qwen2.5-14B-Instruct-AWQ",
    )
    recorded_calls: list[dict] = []

    async def _fake_create(**kwargs):
        recorded_calls.append(kwargs)
        guided = kwargs.get("extra_body", {}).get("guided_json", {})
        props = guided.get("properties", {})
        if "diagnosis_note" in props:
            return _fake_chat_completion(
                '{"diagnosis_note": "Past time marker with base verb.", '
                '"has_mistake": true, '
                '"correction_card": {"original_text": "Yesterday I watch two video", '
                '"natural_text": "Yesterday, I watched two videos.", '
                '"explanation_vi": "Dùng quá khứ đơn watched và danh từ số nhiều videos."}}'
            )
        return _fake_chat_completion(
            '{"vietnamese_hint": "Xem video rất tuyệt! Bạn theo dõi những kênh nào?", '
            '"suggested_replies": ["I usually watch BBC Learning English.", "I follow a few tech channels on YouTube."]}'
        )

    client._client.chat.completions.create = _fake_create  # type: ignore[method-assign]

    try:
        # 1. Pure Vietnamese TRANSLATE -> 0 API calls
        skip_res = await client.analyze_grammar(
            user_text="Dịch sang tiếng Anh: Hôm nay trời đẹp quá",
            category=ContentCategory.TRANSLATE,
            cefr_level="A2",
            history=[],
        )
        assert skip_res.has_mistake is False
        assert len(recorded_calls) == 0

        # 2. DAILY_TALK grammar audit -> passes prior history + temperature=0.0 + GrammarAuditSchema
        history = [{"role": "assistant", "content": "Do you prefer reading or watching videos?"}]
        gram_res = await client.analyze_grammar(
            user_text="Yesterday I watch two video",
            category=ContentCategory.DAILY_TALK,
            cefr_level="A2",
            history=history,
        )
        assert gram_res.has_mistake is True
        assert gram_res.correction_card is not None
        assert len(recorded_calls) == 1
        gram_call = recorded_calls[0]
        assert gram_call["temperature"] == 0.0
        assert gram_call["extra_body"]["guided_json"] == GrammarAuditSchema.model_json_schema()
        gram_user_prompt = gram_call["messages"][-1]["content"]
        assert "Do you prefer reading or watching videos?" in gram_user_prompt
        assert "Yesterday I watch two video" in gram_user_prompt

        # 3. Empty assistant_reply -> short-circuits with 0 API calls
        empty_comp = await client.generate_reply_companion(
            user_text="Yesterday I watch two video",
            assistant_reply="   ",
            category=ContentCategory.DAILY_TALK,
            cefr_level="A2",
            history=history,
        )
        assert empty_comp.vietnamese_hint == ""
        assert empty_comp.suggested_replies == []
        assert len(recorded_calls) == 1

        # 4. Real assistant_reply -> passes exact assistant_reply + history + temperature=0.1 + ReplyCompanionSchema
        comp_res = await client.generate_reply_companion(
            user_text="Yesterday I watch two video",
            assistant_reply="Watching videos is great! What channels do you follow?",
            category=ContentCategory.DAILY_TALK,
            cefr_level="A2",
            history=history,
        )
        assert "kênh nào" in comp_res.vietnamese_hint
        assert len(comp_res.suggested_replies) == 2
        assert len(recorded_calls) == 2
        comp_call = recorded_calls[1]
        assert comp_call["temperature"] == 0.1
        assert comp_call["extra_body"]["guided_json"] == ReplyCompanionSchema.model_json_schema()
        comp_user_prompt = comp_call["messages"][-1]["content"]
        assert "Watching videos is great! What channels do you follow?" in comp_user_prompt
        assert "Do you prefer reading or watching videos?" in comp_user_prompt
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_vastai_analyze_grammar_suppresses_identical_correction_card():
    client = VastAiVllmClient(
        base_url="http://127.0.0.1:8001/v1",
        api_key="EMPTY",
        model_name="Qwen/Qwen2.5-14B-Instruct-AWQ",
    )

    async def _fake_identical(**kwargs):
        return _fake_chat_completion(
            '{"diagnosis_note": "Already natural.", '
            '"has_mistake": true, '
            '"correction_card": {"original_text": "I like reading books.", '
            '"natural_text": "  I like reading books. ", '
            '"explanation_vi": "Câu đã đúng."}}'
        )

    client._client.chat.completions.create = _fake_identical  # type: ignore[method-assign]
    try:
        res = await client.analyze_grammar(
            user_text="I like reading books.",
            category=ContentCategory.DAILY_TALK,
            cefr_level="A2",
            history=[],
        )
        assert res.has_mistake is False
        assert res.correction_card is None
    finally:
        await client.close()


# --- Task 2: Staged Workflow Orchestration Tests ---

from app.services.tutor_engine import (  # noqa: E402
    BubbleDeltaEvent,
    HistoryTurn,
    PedagogyEvent,
    TtsReadyEvent,
)
from langs_graph.clients.tts_client import MockTtsClient  # noqa: E402
from langs_graph.schemas import CorrectionCardSchema, PedagogySchema  # noqa: E402
from langs_graph.workflow import LangsTutorEngine, _sanitize_pedagogy  # noqa: E402


async def _dummy_save_audio(audio_key: str, audio_bytes: bytes) -> str:
    return f"http://test/api/v1/media/{audio_key}"


@pytest.mark.asyncio
async def test_workflow_passes_exact_streamed_reply_and_history_to_stage2():
    call_order: list[str] = []
    captured: dict[str, object] = {}

    class _SpyLlm(MockDevAiClient):
        async def stream_primary_reply(self, **kwargs):
            call_order.append("stream_start")
            yield "Great choice! "
            yield "Do you prefer reading books or watching videos for learning?"
            call_order.append("stream_done")

        async def analyze_grammar(self, **kwargs):
            call_order.append("analyze_grammar")
            captured["grammar_history"] = kwargs["history"]
            return await super().analyze_grammar(**kwargs)

        async def generate_reply_companion(self, **kwargs):
            call_order.append("generate_reply_companion")
            captured["assistant_reply"] = kwargs["assistant_reply"]
            captured["companion_history"] = kwargs["history"]
            return await super().generate_reply_companion(**kwargs)

    engine = LangsTutorEngine(llm_client=_SpyLlm(), tts_client=MockTtsClient())
    history = [
        HistoryTurn(role="user", content="I want to improve my English."),
        HistoryTurn(role="assistant", content="Welcome! How much time do you study each day?"),
    ]
    events = []
    async for evt in engine.stream_text_turn(
        user_id="u-1",
        conversation_id="c-1",
        message_id="m-1",
        user_text="Yesterday I go to coffee shop",
        cefr_level="A2",
        history=history,
        save_audio=_dummy_save_audio,
    ):
        events.append(evt)

    assert call_order[:2] == ["stream_start", "stream_done"]
    assert set(call_order[2:]) == {"analyze_grammar", "generate_reply_companion"}
    assert (
        captured["assistant_reply"]
        == "Great choice! Do you prefer reading books or watching videos for learning?"
    )
    assert len(captured["companion_history"]) == 2  # type: ignore[arg-type]

    final_bubble_idx = next(
        i for i, e in enumerate(events) if isinstance(e, BubbleDeltaEvent) and e.is_final
    )
    pedagogy_idx = next(i for i, e in enumerate(events) if isinstance(e, PedagogyEvent))
    assert final_bubble_idx < pedagogy_idx

    pedagogy = events[pedagogy_idx]
    assert isinstance(pedagogy, PedagogyEvent)
    assert pedagogy.has_mistake is True
    assert pedagogy.correction is not None
    assert "đọc sách hay xem video" in pedagogy.vietnamese_hint.lower()
    assert any("prefer watching videos" in r.lower() for r in pedagogy.suggested_replies)


@pytest.mark.asyncio
async def test_stage2_partial_specialist_failure_preserves_surviving_pedagogy():
    class _GrammarFailsLlm(MockDevAiClient):
        async def analyze_grammar(self, **kwargs):
            raise RuntimeError("grammar timeout")

    engine_a = LangsTutorEngine(llm_client=_GrammarFailsLlm(), tts_client=MockTtsClient())
    events_a = [
        e
        async for e in engine_a.stream_text_turn(
            user_id="u-1",
            conversation_id="c-1",
            message_id="m-a",
            user_text="Yesterday I go to coffee shop",
            cefr_level="A2",
            history=[],
            save_audio=_dummy_save_audio,
        )
    ]
    ped_a = next(e for e in events_a if isinstance(e, PedagogyEvent))
    assert ped_a.has_mistake is False
    assert ped_a.correction is None
    assert ped_a.vietnamese_hint != ""
    assert len(ped_a.suggested_replies) >= 2

    class _CompanionFailsLlm(MockDevAiClient):
        async def generate_reply_companion(self, **kwargs):
            raise RuntimeError("companion timeout")

    engine_b = LangsTutorEngine(llm_client=_CompanionFailsLlm(), tts_client=MockTtsClient())
    events_b = [
        e
        async for e in engine_b.stream_text_turn(
            user_id="u-1",
            conversation_id="c-1",
            message_id="m-b",
            user_text="Yesterday I go to coffee shop",
            cefr_level="A2",
            history=[],
            save_audio=_dummy_save_audio,
        )
    ]
    ped_b = next(e for e in events_b if isinstance(e, PedagogyEvent))
    assert ped_b.has_mistake is True
    assert ped_b.correction is not None
    assert ped_b.vietnamese_hint == ""
    assert ped_b.suggested_replies == []


@pytest.mark.asyncio
async def test_empty_primary_reply_skips_stage2_tts_and_pedagogy():
    stage2_calls = 0

    class _BlankReplyLlm(MockDevAiClient):
        async def stream_primary_reply(self, **kwargs):
            yield "   "

        async def analyze_grammar(self, **kwargs):
            nonlocal stage2_calls
            stage2_calls += 1
            return await super().analyze_grammar(**kwargs)

        async def generate_reply_companion(self, **kwargs):
            nonlocal stage2_calls
            stage2_calls += 1
            return await super().generate_reply_companion(**kwargs)

    class _SpyTts(MockTtsClient):
        async def synthesize(self, text: str) -> bytes | None:
            nonlocal stage2_calls
            stage2_calls += 1
            return await super().synthesize(text)

    engine = LangsTutorEngine(llm_client=_BlankReplyLlm(), tts_client=_SpyTts())
    events = [
        e
        async for e in engine.stream_text_turn(
            user_id="u-1",
            conversation_id="c-1",
            message_id="m-empty",
            user_text="Hello there",
            cefr_level="A2",
            history=[],
            save_audio=_dummy_save_audio,
        )
    ]
    assert stage2_calls == 0
    assert any(isinstance(e, BubbleDeltaEvent) and e.is_final for e in events)
    assert not any(isinstance(e, TtsReadyEvent) for e in events)
    assert not any(isinstance(e, PedagogyEvent) for e in events)


def test_sanitize_pedagogy_drops_identical_correction():
    sanitized = _sanitize_pedagogy(
        PedagogySchema(
            vietnamese_hint="Mình đồng ý.",
            has_mistake=True,
            correction_card=CorrectionCardSchema(
                original_text="I agree.",
                natural_text="  I agree.  ",
                explanation_vi="Câu đã đúng.",
            ),
            suggested_replies=["  I agree with you.  ", "   "],
        )
    )
    assert sanitized.has_mistake is False
    assert sanitized.correction_card is None
    assert sanitized.suggested_replies == ["I agree with you."]


# --- Code Review Fix-Pass Regression Tests ---


def test_broken_english_carriers_with_quoted_vietnamese_are_audited_not_skipped():
    # Broken/varied English carrier sentences embedding quoted Vietnamese MUST be audited (False)
    assert (
        is_pure_vietnamese_translate_request(
            "How I say 'trễ xe buýt' in English?",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "How to says 'trễ xe buýt' in English?",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "Translate 'xin chào' into English",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    assert (
        is_pure_vietnamese_translate_request(
            "I don't know how to says 'trễ xe buýt' in English",
            ContentCategory.TRANSLATE,
        )
        is False
    )
    # Pure Vietnamese requests (even with quoted Vietnamese) MUST fast-skip (True)
    assert (
        is_pure_vietnamese_translate_request(
            "Dịch câu 'Tôi bị trễ xe buýt' sang tiếng Anh",
            ContentCategory.TRANSLATE,
        )
        is True
    )


@pytest.mark.asyncio
async def test_vastai_specialist_max_tokens_prevent_json_truncation_on_long_turns():
    client = VastAiVllmClient(
        base_url="http://127.0.0.1:8001/v1",
        api_key="EMPTY",
        model_name="Qwen/Qwen2.5-14B-Instruct-AWQ",
    )
    recorded_calls: list[dict] = []

    async def _fake_create(**kwargs):
        recorded_calls.append(kwargs)
        props = kwargs.get("extra_body", {}).get("guided_json", {}).get("properties", {})
        if "diagnosis_note" in props:
            return _fake_chat_completion(
                '{"diagnosis_note": "Clean.", "has_mistake": false, "correction_card": null}'
            )
        return _fake_chat_completion(
            '{"vietnamese_hint": "Giải thích chi tiết.", "suggested_replies": ["Can I try an example?"]}'
        )

    client._client.chat.completions.create = _fake_create  # type: ignore[method-assign]
    try:
        await client.analyze_grammar(
            user_text="When should I use present perfect instead of past simple?",
            category=ContentCategory.LANGUAGE_QA,
            cefr_level="B1",
            history=[],
        )
        await client.generate_reply_companion(
            user_text="When should I use present perfect instead of past simple?",
            assistant_reply="Use present perfect for unfinished time or life experiences, and past simple for a finished past time.",
            category=ContentCategory.LANGUAGE_QA,
            cefr_level="B1",
            history=[],
        )
        assert recorded_calls[0]["max_tokens"] >= 384
        assert recorded_calls[1]["max_tokens"] >= 450
    finally:
        await client.close()


def test_sanitize_pedagogy_clears_card_when_has_mistake_false_or_blank_fields():
    # 1. has_mistake=False with non-null correction_card must clear correction_card to None
    inconsistent = _sanitize_pedagogy(
        PedagogySchema(
            vietnamese_hint="Xin chào!",
            has_mistake=False,
            correction_card=CorrectionCardSchema(
                original_text="I go",
                natural_text="I went",
                explanation_vi="Quá khứ đơn.",
            ),
            suggested_replies=["Hello!"],
        )
    )
    assert inconsistent.has_mistake is False
    assert inconsistent.correction_card is None

    # 2. Blank explanation_vi or original_text must invalidate the card
    blank_expl = _sanitize_pedagogy(
        PedagogySchema(
            vietnamese_hint="Xin chào!",
            has_mistake=True,
            correction_card=CorrectionCardSchema(
                original_text="Yesterday I go",
                natural_text="Yesterday I went",
                explanation_vi="   ",
            ),
            suggested_replies=[],
        )
    )
    assert blank_expl.has_mistake is False
    assert blank_expl.correction_card is None

    # 3. Valid card strips surrounding whitespace from fields
    valid = _sanitize_pedagogy(
        PedagogySchema(
            vietnamese_hint="  Xin chào!  ",
            has_mistake=True,
            correction_card=CorrectionCardSchema(
                original_text="  Yesterday I go  ",
                natural_text="  Yesterday, I went.  ",
                explanation_vi="  Dùng quá khứ đơn went.  ",
            ),
            suggested_replies=["  Got it!  "],
        )
    )
    assert valid.has_mistake is True
    assert valid.correction_card is not None
    assert valid.correction_card.original_text == "Yesterday I go"
    assert valid.correction_card.natural_text == "Yesterday, I went."
    assert valid.correction_card.explanation_vi == "Dùng quá khứ đơn went."
