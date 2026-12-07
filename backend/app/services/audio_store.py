"""Audio storage with 15-minute hot RAM cache and MinIO/local-disk persistence."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import datetime
import hashlib
import hmac
from pathlib import Path
import time
from typing import Protocol
import urllib.parse

import httpx


class BackingAudioStore(Protocol):
    async def put_bytes(self, key: str, data: bytes, content_type: str = "audio/wav") -> None: ...
    async def get_bytes(self, key: str) -> bytes | None: ...


class LocalDiskAudioStore:
    """Zero-daemon local filesystem audio store for development and tests."""

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        safe_name = Path(key).name
        if not safe_name or safe_name in {".", ".."}:
            raise ValueError(f"Invalid audio key: {key}")
        return self._base_dir / safe_name

    async def put_bytes(self, key: str, data: bytes, content_type: str = "audio/wav") -> None:
        path = self._resolve(key)
        await asyncio.to_thread(path.write_bytes, data)

    async def get_bytes(self, key: str) -> bytes | None:
        path = self._resolve(key)
        if not path.exists():
            return None
        return await asyncio.to_thread(path.read_bytes)


class MinioHttpAudioStore:
    """Minimal S3 Signature V4 HTTP store for MinIO/S3 without heavy SDK overhead."""

    def __init__(self, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._bucket = bucket
        self._access_key = access_key
        self._secret_key = secret_key
        self._client = httpx.AsyncClient(timeout=10.0)

    def _sign_headers(self, method: str, key: str, payload: bytes, content_type: str = "") -> tuple[str, dict[str, str]]:
        parsed = urllib.parse.urlparse(self._endpoint)
        host = parsed.netloc
        now = datetime.datetime.now(datetime.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        region = "us-east-1"
        service = "s3"

        canonical_uri = f"/{self._bucket}/{urllib.parse.quote(key, safe='')}"
        payload_hash = hashlib.sha256(payload).hexdigest()

        headers_to_sign = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers_to_sign["content-type"] = content_type

        sorted_keys = sorted(headers_to_sign.keys())
        canonical_headers = "".join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)
        canonical_request = f"{method}\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        scope = f"{date_stamp}/{region}/{service}/aws4_request"
        string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical_request.encode()).hexdigest()}"

        def _hmac(key_bytes: bytes, msg: str) -> bytes:
            return hmac.new(key_bytes, msg.encode("utf-8"), hashlib.sha256).digest()

        k_date = _hmac(f"AWS4{self._secret_key}".encode("utf-8"), date_stamp)
        k_region = _hmac(k_date, region)
        k_service = _hmac(k_region, service)
        k_signing = _hmac(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        auth = (
            f"AWS4-HMAC-SHA256 Credential={self._access_key}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        headers = {k: v for k, v in headers_to_sign.items() if k != "host"}
        headers["Authorization"] = auth
        return f"{self._endpoint}{canonical_uri}", headers

    async def put_bytes(self, key: str, data: bytes, content_type: str = "audio/wav") -> None:
        url, headers = self._sign_headers("PUT", key, data, content_type=content_type)
        resp = await self._client.put(url, content=data, headers=headers)
        resp.raise_for_status()

    async def get_bytes(self, key: str) -> bytes | None:
        url, headers = self._sign_headers("GET", key, b"")
        resp = await self._client.get(url, headers=headers)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    async def close(self) -> None:
        await self._client.aclose()


class AudioStore:
    """Combines an in-RAM 15-minute hot cache with durable backing storage."""

    def __init__(
        self,
        backing: BackingAudioStore,
        *,
        ttl_seconds: int = 900,
        max_items: int = 256,
    ) -> None:
        self._backing = backing
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items
        self._cache: OrderedDict[str, tuple[bytes, float]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def save_audio(self, key: str, data: bytes, content_type: str = "audio/wav") -> str:
        async with self._lock:
            self._evict_locked()
            self._cache[key] = (data, time.time() + self._ttl_seconds)
            self._cache.move_to_end(key)
        await self._backing.put_bytes(key, data, content_type=content_type)
        return key

    async def load_audio(self, key: str) -> bytes | None:
        now = time.time()
        async with self._lock:
            entry = self._cache.get(key)
            if entry is not None:
                data, expires_at = entry
                if expires_at > now:
                    self._cache.move_to_end(key)
                    return data
                self._cache.pop(key, None)

        data = await self._backing.get_bytes(key)
        if data is not None:
            async with self._lock:
                self._evict_locked()
                self._cache[key] = (data, time.time() + self._ttl_seconds)
                self._cache.move_to_end(key)
        return data

    def _evict_locked(self) -> None:
        now = time.time()
        expired = [k for k, (_, exp) in self._cache.items() if exp <= now]
        for k in expired:
            self._cache.pop(k, None)
        while len(self._cache) >= self._max_items:
            self._cache.popitem(last=False)


def create_audio_store(
    *,
    s3_endpoint: str,
    s3_bucket: str,
    s3_access_key: str,
    s3_secret_key: str,
    local_audio_dir: str,
) -> AudioStore:
    if s3_endpoint.strip():
        backing: BackingAudioStore = MinioHttpAudioStore(
            endpoint=s3_endpoint.strip(),
            bucket=s3_bucket,
            access_key=s3_access_key,
            secret_key=s3_secret_key,
        )
    else:
        backing = LocalDiskAudioStore(local_audio_dir)
    return AudioStore(backing)
