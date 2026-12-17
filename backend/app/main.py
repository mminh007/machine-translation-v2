"""Unified FastAPI + grpc.aio application entrypoint."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
import grpc

from app.api import auth, conversations, media
from app.auth.session_cache import create_token_session_cache
from app.config import Settings, get_settings
from app.db.session import DatabaseManager
from app.grpc_server.interceptors import JwtAuthInterceptor
from app.grpc_server.servicer import TutorChatServicer
from app.proto_gen import tutor_chat_pb2_grpc
from app.services.audio_store import create_audio_store
from app.services.tutor_engine import FallbackStubTutorEngine, TutorEngineProtocol


def _build_tutor_engine(settings: Settings) -> TutorEngineProtocol:
    try:
        from langs_graph.workflow import LangsTutorEngine  # type: ignore[import-not-found]

        return LangsTutorEngine.from_settings(
            ai_provider=settings.ai_provider,
            vllm_base_url=settings.vastai_vllm_base_url,
            vllm_api_key=settings.vastai_vllm_api_key,
            model_name=settings.vastai_model_name,
            guardrail_url=settings.vastai_guardrail_url,
            tts_url=settings.vastai_tts_url,
        )
    except ImportError:
        return FallbackStubTutorEngine()


def create_app(
    settings: Settings | None = None,
    tutor_engine: TutorEngineProtocol | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    cfg.ensure_local_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = DatabaseManager(cfg.database_url)
        await db.init_schema()
        token_cache = create_token_session_cache(cfg.redis_url)
        audio_store = create_audio_store(
            s3_endpoint=cfg.s3_endpoint,
            s3_bucket=cfg.s3_bucket,
            s3_access_key=cfg.s3_access_key,
            s3_secret_key=cfg.s3_secret_key,
            local_audio_dir=cfg.local_audio_dir,
        )
        engine = tutor_engine or _build_tutor_engine(cfg)

        interceptor = JwtAuthInterceptor(
            secret_key=cfg.jwt_secret_key,
            algorithm=cfg.jwt_algorithm,
            token_cache=token_cache,
        )
        grpc_server = grpc.aio.server(interceptors=[interceptor])
        servicer = TutorChatServicer(
            db=db,
            audio_store=audio_store,
            tutor_engine=engine,
            public_backend_url=cfg.public_backend_url,
        )
        tutor_chat_pb2_grpc.add_TutorChatServiceServicer_to_server(servicer, grpc_server)
        bound_port = grpc_server.add_insecure_port(f"{cfg.grpc_host}:{cfg.grpc_port}")
        await grpc_server.start()

        app.state.settings = cfg
        app.state.db = db
        app.state.token_cache = token_cache
        app.state.audio_store = audio_store
        app.state.tutor_engine = engine
        app.state.grpc_server = grpc_server
        app.state.grpc_bound_port = bound_port

        try:
            yield
        finally:
            await grpc_server.stop(grace=2)
            close_fn = getattr(engine, "close", None)
            if callable(close_fn):
                await close_fn()
            await token_cache.close()
            await db.dispose()

    app = FastAPI(title="langs Backend API", version="0.1.0", lifespan=lifespan)
    app.include_router(auth.router)
    app.include_router(conversations.router)
    app.include_router(media.router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    loop_mode = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run(app, host="0.0.0.0", port=8000, loop=loop_mode)
