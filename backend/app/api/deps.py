"""FastAPI dependency helpers for DB sessions, current user, and shared singletons."""

from __future__ import annotations

from collections.abc import AsyncIterator
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import TokenPayload, decode_access_token
from app.auth.session_cache import TokenSessionCache
from app.config import Settings
from app.db.models import User
from app.db.session import DatabaseManager
from app.services.audio_store import AudioStore

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db_manager(request: Request) -> DatabaseManager:
    return request.app.state.db


def get_token_cache(request: Request) -> TokenSessionCache:
    return request.app.state.token_cache


def get_audio_store(request: Request) -> AudioStore:
    return request.app.state.audio_store


async def get_db_session(db: DatabaseManager = Depends(get_db_manager)) -> AsyncIterator[AsyncSession]:
    async with db.session_factory() as session:
        yield session


async def get_current_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_app_settings),
    token_cache: TokenSessionCache = Depends(get_token_cache),
) -> TokenPayload:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    try:
        payload = decode_access_token(
            credentials.credentials,
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc

    if await token_cache.is_revoked(payload.jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")
    return payload


async def get_current_user(
    payload: TokenPayload = Depends(get_current_token_payload),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    result = await session.execute(select(User).where(User.id == payload.user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def parse_uuid_or_400(raw_id: str, field_name: str = "id") -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid {field_name}") from exc
