"""Conversation and message retrieval endpoints scoped strictly to user_id."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session, parse_uuid_or_400
from app.db.models import Conversation, Message, User

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    title: str = Field(default="English Practice", min_length=1, max_length=200)


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    input_mode: str
    content_text: str
    tts_audio_key: str | None = None
    tts_audio_url: str | None = None
    pedagogy_data: dict[str, Any] | None = None
    is_blocked: bool
    block_reason: str | None = None
    ttft_ms: int | None = None
    created_at: datetime


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationResponse:
    conv = Conversation(user_id=user.id, title=body.title.strip())
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    return ConversationResponse(
        id=str(conv.id),
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConversationResponse]:
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(20)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [
        ConversationResponse(
            id=str(c.id),
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in rows
    ]


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
async def get_conversation_messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[MessageResponse]:
    conv_uuid = parse_uuid_or_400(conversation_id, "conversation_id")
    conv = (
        await session.execute(select(Conversation).where(Conversation.id == conv_uuid))
    ).scalar_one_or_none()
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    stmt = (
        select(Message)
        .where(Message.conversation_id == conv_uuid)
        .order_by(Message.created_at.asc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [
        MessageResponse(
            id=str(m.id),
            conversation_id=str(m.conversation_id),
            role=m.role,
            input_mode=m.input_mode,
            content_text=m.content_text,
            tts_audio_key=m.tts_audio_key,
            tts_audio_url=f"/api/v1/media/{m.tts_audio_key}" if m.tts_audio_key else None,
            pedagogy_data=m.pedagogy_data,
            is_blocked=m.is_blocked,
            block_reason=m.block_reason,
            ttft_ms=m.ttft_ms,
            created_at=m.created_at,
        )
        for m in rows
    ]
