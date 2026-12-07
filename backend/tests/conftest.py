"""Shared pytest fixtures for backend FastAPI + gRPC tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest_asyncio

from app.config import Settings
from app.main import create_app


@pytest_asyncio.fixture
async def backend_env(tmp_path: Path) -> AsyncIterator[tuple[object, httpx.AsyncClient, int]]:
    db_file = tmp_path / "test_langs.db"
    audio_dir = tmp_path / "audio"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        redis_url="",
        s3_endpoint="",
        local_audio_dir=str(audio_dir),
        jwt_secret_key="test-secret-key-at-least-32-bytes-long",
        grpc_host="127.0.0.1",
        grpc_port=0,
        public_backend_url="http://test",
        ai_provider="mock",
    )
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client, app.state.grpc_bound_port
