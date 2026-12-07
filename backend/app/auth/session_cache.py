"""Token revocation cache using Redis with an in-memory TTL fallback."""

from __future__ import annotations

import asyncio
import time
from typing import Protocol


class TokenSessionCache(Protocol):
    async def revoke(self, jti: str, exp_epoch: int) -> None: ...
    async def is_revoked(self, jti: str) -> bool: ...
    async def close(self) -> None: ...


class InMemoryTokenCache:
    """Thread/async-safe in-memory revocation store for zero-daemon local dev & tests."""

    def __init__(self) -> None:
        self._revoked: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def revoke(self, jti: str, exp_epoch: int) -> None:
        async with self._lock:
            self._purge_expired_locked()
            self._revoked[jti] = float(exp_epoch)

    async def is_revoked(self, jti: str) -> bool:
        async with self._lock:
            self._purge_expired_locked()
            return jti in self._revoked

    async def close(self) -> None:
        return None

    def _purge_expired_locked(self) -> None:
        now = time.time()
        expired = [k for k, exp in self._revoked.items() if exp <= now]
        for k in expired:
            self._revoked.pop(k, None)


class RedisTokenCache:
    """Redis-backed JWT revocation cache for multi-worker deployments."""

    def __init__(self, redis_url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(redis_url, decode_responses=True)

    async def revoke(self, jti: str, exp_epoch: int) -> None:
        ttl = max(1, int(exp_epoch - time.time()))
        await self._client.setex(f"jwt:revoked:{jti}", ttl, "1")

    async def is_revoked(self, jti: str) -> bool:
        val = await self._client.get(f"jwt:revoked:{jti}")
        return val is not None

    async def close(self) -> None:
        await self._client.aclose()


def create_token_session_cache(redis_url: str) -> TokenSessionCache:
    if redis_url.strip():
        return RedisTokenCache(redis_url.strip())
    return InMemoryTokenCache()
