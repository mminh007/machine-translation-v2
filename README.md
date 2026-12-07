# langs — English Learning Chatbot (Translate + Daily Talk)

Ultra-low-latency English learning and translation assistant built with a 3-part architecture:

1. **Web UI (`frontend/`):** ASP.NET Core Blazor Web App (.NET 9 Interactive Server) + Bootstrap 5 + HTML/CSS, communicating with Python over persistent HTTP/2 gRPC streaming and REST.
2. **AI Graph (`ai_graph/`):** Directed Fast LangGraph with parallel fan-out, 3-layer Guardrails, 5-way Content & Intent Router, structured Pydantic/Guided JSON output, and Vast.ai RTX 3090 (`Qwen2.5-14B-Instruct-AWQ` + `Kokoro-82M` TTS) deployment scripts.
3. **Backend (`backend/`):** Unified FastAPI (Auth, Profile, Conversation, Media) + `grpc.aio` Streaming Server backed by PostgreSQL, Redis, and MinIO (with zero-daemon SQLite/in-memory/disk fallbacks for local dev & CI).

## Repository Layout

```text
protos/     # Shared Protobuf service & streaming contracts
backend/    # FastAPI + gRPC Asyncio server, SQLAlchemy models, Alembic migrations
ai_graph/   # LangGraph workflow, 3-layer guardrails, content router, Vast.ai clients
frontend/   # ASP.NET Core Blazor Web App (.NET 9 + Bootstrap 5) & xUnit tests
deploy/     # Docker Compose infrastructure & Vast.ai RTX 3090 scripts
docs/       # Public technical documentation
```

## Documentation

- [docs/README.md](./docs/README.md)
- [docs/architecture.md](./docs/architecture.md)
