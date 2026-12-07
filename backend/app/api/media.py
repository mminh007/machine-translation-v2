"""Media streaming and healthcheck endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_audio_store, get_db_session
from app.config import Settings
from app.services.audio_store import AudioStore

router = APIRouter(tags=["media", "health"])


@router.get("/api/v1/media/{audio_key}")
async def get_media_audio(
    audio_key: str,
    audio_store: AudioStore = Depends(get_audio_store),
) -> Response:
    safe_key = Path(audio_key).name
    if not safe_key or safe_key != audio_key:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid audio key")
    data = await audio_store.load_audio(safe_key)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audio not found")
    return Response(
        content=data,
        media_type="audio/wav",
        headers={"Cache-Control": "public, max-age=900"},
    )


@router.get("/health")
async def health_check(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    await session.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "ai_provider": settings.ai_provider,
        "grpc_port": getattr(request.app.state, "grpc_bound_port", settings.grpc_port),
    }
