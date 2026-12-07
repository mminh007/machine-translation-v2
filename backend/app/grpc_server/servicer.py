"""TutorChatService gRPC servicer streaming AI graph events and persisting turns."""

from __future__ import annotations

from collections.abc import AsyncIterator
import time
import uuid

import grpc
from sqlalchemy import select

from app.db.models import Conversation, Message, User, utc_now
from app.db.session import DatabaseManager
from app.grpc_server.interceptors import current_user_id_ctx
from app.proto_gen import tutor_chat_pb2, tutor_chat_pb2_grpc
from app.services.audio_store import AudioStore
from app.services.tutor_engine import (
    BubbleDeltaEvent,
    GuardrailBlockEvent,
    HistoryTurn,
    PedagogyEvent,
    StatusEvent,
    TtsReadyEvent,
    TutorEngineProtocol,
    make_audio_saver,
)

_STATE_MAP = {
    "READING": tutor_chat_pb2.READING,
    "THINKING": tutor_chat_pb2.THINKING,
    "ANALYZING": tutor_chat_pb2.ANALYZING,
}


class TutorChatServicer(tutor_chat_pb2_grpc.TutorChatServiceServicer):
    """Implements StreamTextChat (Phase 1) and reserves StreamVoiceChat (Phase 2)."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        audio_store: AudioStore,
        tutor_engine: TutorEngineProtocol,
        public_backend_url: str,
    ) -> None:
        self._db = db
        self._audio_store = audio_store
        self._tutor_engine = tutor_engine
        self._save_audio = make_audio_saver(audio_store, public_backend_url)

    async def StreamTextChat(
        self,
        request: tutor_chat_pb2.TextChatRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[tutor_chat_pb2.ChatStreamEvent]:
        user_id = current_user_id_ctx.get()
        if user_id is None:
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing authenticated user")
            return

        user_text = (request.message_text or "").strip()
        if not user_text:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "message_text must not be empty")
            return

        conv_uuid, cefr_level, history = await self._prepare_turn(
            user_id=user_id,
            raw_conversation_id=request.conversation_id,
            user_text=user_text,
        )
        if conv_uuid is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Conversation not found")
            return

        assistant_msg_id = uuid.uuid4()
        assistant_msg_id_str = str(assistant_msg_id)
        conv_id_str = str(conv_uuid)

        turn_start = time.perf_counter()
        ttft_ms: int | None = None
        reply_parts: list[str] = []
        tts_audio_key: str | None = None
        pedagogy_payload: dict | None = None
        is_blocked = False
        block_reason: str | None = None

        async for event in self._tutor_engine.stream_text_turn(
            user_id=str(user_id),
            conversation_id=conv_id_str,
            message_id=assistant_msg_id_str,
            user_text=user_text,
            cefr_level=cefr_level,
            history=history,
            save_audio=self._save_audio,
        ):
            now_ms = int(time.time() * 1000)

            if isinstance(event, StatusEvent):
                yield tutor_chat_pb2.ChatStreamEvent(
                    conversation_id=conv_id_str,
                    timestamp_ms=now_ms,
                    status=tutor_chat_pb2.StatusUpdate(
                        state=_STATE_MAP.get(event.state, tutor_chat_pb2.THINKING),
                        label=event.label,
                    ),
                )
            elif isinstance(event, BubbleDeltaEvent):
                if ttft_ms is None and event.delta_text:
                    ttft_ms = max(1, int((time.perf_counter() - turn_start) * 1000))
                if event.delta_text:
                    reply_parts.append(event.delta_text)
                yield tutor_chat_pb2.ChatStreamEvent(
                    conversation_id=conv_id_str,
                    timestamp_ms=now_ms,
                    bubble_chunk=tutor_chat_pb2.MainBubbleChunk(
                        message_id=assistant_msg_id_str,
                        delta_text=event.delta_text,
                        is_final=event.is_final,
                    ),
                )
            elif isinstance(event, TtsReadyEvent):
                tts_audio_key = event.audio_key
                yield tutor_chat_pb2.ChatStreamEvent(
                    conversation_id=conv_id_str,
                    timestamp_ms=now_ms,
                    tts_ready=tutor_chat_pb2.TtsAudioReady(
                        message_id=assistant_msg_id_str,
                        audio_key=event.audio_key,
                        audio_url=event.audio_url,
                    ),
                )
            elif isinstance(event, PedagogyEvent):
                pedagogy_payload = {
                    "vietnamese_hint": event.vietnamese_hint,
                    "has_mistake": event.has_mistake,
                    "correction_card": (
                        {
                            "original_text": event.correction.original_text,
                            "natural_text": event.correction.natural_text,
                            "explanation_vi": event.correction.explanation_vi,
                        }
                        if event.correction
                        else None
                    ),
                    "pronunciation_words": [
                        {
                            "word": w.word,
                            "score": w.score,
                            "level": w.level,
                            "ipa": w.ipa,
                        }
                        for w in event.pronunciation_words
                    ],
                    "suggested_replies": list(event.suggested_replies),
                }
                proto_pedagogy = tutor_chat_pb2.PedagogyMetadata(
                    message_id=assistant_msg_id_str,
                    vietnamese_hint=event.vietnamese_hint,
                    has_mistake=event.has_mistake,
                    suggested_replies=event.suggested_replies,
                )
                if event.correction is not None:
                    proto_pedagogy.correction.CopyFrom(
                        tutor_chat_pb2.CorrectionCard(
                            original_text=event.correction.original_text,
                            natural_text=event.correction.natural_text,
                            explanation_vi=event.correction.explanation_vi,
                        )
                    )
                for pw in event.pronunciation_words:
                    proto_pedagogy.pronunciation_words.append(
                        tutor_chat_pb2.PronunciationWord(
                            word=pw.word,
                            score=pw.score,
                            level=pw.level,
                            ipa=pw.ipa,
                        )
                    )
                yield tutor_chat_pb2.ChatStreamEvent(
                    conversation_id=conv_id_str,
                    timestamp_ms=now_ms,
                    pedagogy=proto_pedagogy,
                )
            elif isinstance(event, GuardrailBlockEvent):
                is_blocked = True
                block_reason = event.category
                if ttft_ms is None:
                    ttft_ms = max(1, int((time.perf_counter() - turn_start) * 1000))
                reply_parts = [event.standard_message]
                yield tutor_chat_pb2.ChatStreamEvent(
                    conversation_id=conv_id_str,
                    timestamp_ms=now_ms,
                    guardrail_block=tutor_chat_pb2.GuardrailBlock(
                        message_id=assistant_msg_id_str,
                        standard_message=event.standard_message,
                        category=event.category,
                    ),
                )

        await self._persist_assistant_message(
            message_id=assistant_msg_id,
            conversation_id=conv_uuid,
            content_text="".join(reply_parts).strip(),
            tts_audio_key=tts_audio_key,
            pedagogy_data=pedagogy_payload,
            is_blocked=is_blocked,
            block_reason=block_reason,
            ttft_ms=ttft_ms,
        )

    async def StreamVoiceChat(self, request_iterator, context: grpc.aio.ServicerContext):
        await context.abort(
            grpc.StatusCode.UNIMPLEMENTED,
            "StreamVoiceChat is scheduled for Phase 2 after Text Chat stabilization.",
        )
        if False:
            yield tutor_chat_pb2.ChatStreamEvent()  # pragma: no cover

    async def _prepare_turn(
        self,
        *,
        user_id: uuid.UUID,
        raw_conversation_id: str,
        user_text: str,
    ) -> tuple[uuid.UUID | None, str, list[HistoryTurn]]:
        async with self._db.session_factory() as session:
            user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
            if user is None:
                return None, "A2", []

            conv: Conversation | None = None
            if raw_conversation_id.strip():
                try:
                    parsed_conv_id = uuid.UUID(raw_conversation_id.strip())
                except ValueError:
                    return None, user.cefr_level, []
                conv = (
                    await session.execute(select(Conversation).where(Conversation.id == parsed_conv_id))
                ).scalar_one_or_none()
                if conv is None or conv.user_id != user_id:
                    return None, user.cefr_level, []
            else:
                conv = Conversation(user_id=user_id, title=user_text[:60] or "English Practice")
                session.add(conv)
                await session.flush()

            prior_stmt = (
                select(Message)
                .where(Message.conversation_id == conv.id, Message.is_blocked.is_(False))
                .order_by(Message.created_at.desc())
                .limit(8)
            )
            prior_rows = list(reversed((await session.execute(prior_stmt)).scalars().all()))
            history = [HistoryTurn(role=m.role, content=m.content_text) for m in prior_rows]

            user_msg = Message(
                conversation_id=conv.id,
                role="user",
                input_mode="text",
                content_text=user_text,
            )
            session.add(user_msg)
            conv.updated_at = utc_now()
            await session.commit()
            return conv.id, user.cefr_level, history

    async def _persist_assistant_message(
        self,
        *,
        message_id: uuid.UUID,
        conversation_id: uuid.UUID,
        content_text: str,
        tts_audio_key: str | None,
        pedagogy_data: dict | None,
        is_blocked: bool,
        block_reason: str | None,
        ttft_ms: int | None,
    ) -> None:
        async with self._db.session_factory() as session:
            msg = Message(
                id=message_id,
                conversation_id=conversation_id,
                role="assistant",
                input_mode="text",
                content_text=content_text,
                tts_audio_key=tts_audio_key,
                pedagogy_data=pedagogy_data,
                is_blocked=is_blocked,
                block_reason=block_reason,
                ttft_ms=ttft_ms,
            )
            session.add(msg)
            conv = (
                await session.execute(select(Conversation).where(Conversation.id == conversation_id))
            ).scalar_one_or_none()
            if conv is not None:
                conv.updated_at = utc_now()
            await session.commit()
