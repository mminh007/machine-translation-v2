"""JWT authentication interceptor for grpc.aio."""

from __future__ import annotations

from contextvars import ContextVar
import uuid

import grpc
import jwt

from app.auth.security import decode_access_token
from app.auth.session_cache import TokenSessionCache

current_user_id_ctx: ContextVar[uuid.UUID | None] = ContextVar("current_user_id_ctx", default=None)


def _extract_bearer_token(invocation_metadata: tuple[tuple[str, str | bytes], ...] | None) -> str | None:
    if not invocation_metadata:
        return None
    for key, value in invocation_metadata:
        if key.lower() == "authorization":
            raw = value.decode("utf-8") if isinstance(value, bytes) else str(value)
            parts = raw.strip().split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
                return parts[1].strip()
    return None


def _make_abort_handler(
    handler: grpc.RpcMethodHandler,
    code: grpc.StatusCode,
    detail: str,
) -> grpc.RpcMethodHandler:
    async def _abort_unary_unary(request, context: grpc.aio.ServicerContext):
        await context.abort(code, detail)

    async def _abort_unary_stream(request, context: grpc.aio.ServicerContext):
        await context.abort(code, detail)
        if False:
            yield None  # pragma: no cover

    async def _abort_stream_stream(request_iterator, context: grpc.aio.ServicerContext):
        await context.abort(code, detail)
        if False:
            yield None  # pragma: no cover

    if not handler.request_streaming and handler.response_streaming:
        return grpc.unary_stream_rpc_method_handler(
            _abort_unary_stream,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
    if handler.request_streaming and handler.response_streaming:
        return grpc.stream_stream_rpc_method_handler(
            _abort_stream_stream,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
    return grpc.unary_unary_rpc_method_handler(
        _abort_unary_unary,
        request_deserializer=handler.request_deserializer,
        response_serializer=handler.response_serializer,
    )


def _wrap_handler_with_user(handler: grpc.RpcMethodHandler, user_id: uuid.UUID) -> grpc.RpcMethodHandler:
    if not handler.request_streaming and handler.response_streaming and handler.unary_stream is not None:
        inner = handler.unary_stream

        async def _unary_stream(request, context: grpc.aio.ServicerContext):
            token = current_user_id_ctx.set(user_id)
            try:
                async for item in inner(request, context):
                    yield item
            finally:
                current_user_id_ctx.reset(token)

        return grpc.unary_stream_rpc_method_handler(
            _unary_stream,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )

    if handler.request_streaming and handler.response_streaming and handler.stream_stream is not None:
        inner_ss = handler.stream_stream

        async def _stream_stream(request_iterator, context: grpc.aio.ServicerContext):
            token = current_user_id_ctx.set(user_id)
            try:
                async for item in inner_ss(request_iterator, context):
                    yield item
            finally:
                current_user_id_ctx.reset(token)

        return grpc.stream_stream_rpc_method_handler(
            _stream_stream,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )

    return handler


class JwtAuthInterceptor(grpc.aio.ServerInterceptor):
    """Validates Bearer JWT in gRPC metadata and rejects revoked/invalid tokens."""

    def __init__(
        self,
        *,
        secret_key: str,
        algorithm: str,
        token_cache: TokenSessionCache,
    ) -> None:
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._token_cache = token_cache

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        token = _extract_bearer_token(handler_call_details.invocation_metadata)
        if not token:
            return _make_abort_handler(handler, grpc.StatusCode.UNAUTHENTICATED, "Missing bearer token")

        try:
            payload = decode_access_token(
                token,
                secret_key=self._secret_key,
                algorithm=self._algorithm,
            )
        except (jwt.PyJWTError, ValueError):
            return _make_abort_handler(handler, grpc.StatusCode.UNAUTHENTICATED, "Invalid or expired token")

        if await self._token_cache.is_revoked(payload.jti):
            return _make_abort_handler(handler, grpc.StatusCode.UNAUTHENTICATED, "Token has been revoked")

        return _wrap_handler_with_user(handler, payload.user_id)
