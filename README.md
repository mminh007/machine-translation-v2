# langs — English Learning Chatbot (Translate + Daily Talk)

Ultra-low-latency English learning and translation assistant built with a 3-part architecture:

1. **Web UI (`frontend/`):** ASP.NET Core Blazor Web App (.NET 9 Interactive Server) + Bootstrap 5 + HTML/CSS (zero jQuery), communicating with Python over persistent HTTP/2 gRPC streaming and REST.
2. **AI Graph (`ai_graph/`):** Directed Fast LangGraph with parallel fan-out, 3-layer Guardrails, 5-way Content & Intent Router, structured Pydantic/Guided JSON output, and Vast.ai RTX 3090 (`Qwen2.5-14B-Instruct-AWQ` + bilingual VI/EN `VieNeu-TTS`) deployment scripts.
3. **Backend (`backend/`):** Unified FastAPI (Auth, Profile, Conversations, Media) + `grpc.aio` Streaming Server backed by PostgreSQL, Redis, and MinIO (with zero-daemon SQLite/in-memory/disk fallbacks for local dev & CI).

## Repository Layout

```text
protos/
  tutor_chat.proto                 # Shared Protobuf v1 contract (Text + Phase 2 Voice)
backend/
  app/                             # FastAPI routers, SQLAlchemy 2.0 models, grpc.aio servicer
  alembic/                         # Async Alembic database migrations
  scripts/gen_proto.py             # Generates Python gRPC stubs into backend/app/proto_gen/
  tests/                           # FastAPI & live grpc.aio integration tests
ai_graph/
  langs_graph/                     # Directed Fast LangGraph, 3-layer Guardrails, 5-way Router, Vast.ai/Mock clients
  tests/                           # Guardrail, content classifier & parallel streaming tests
frontend/
  Langs.sln
  src/Langs.Web/                   # .NET 9 Blazor Interactive Server + Bootstrap 5 UI
  tests/Langs.Web.Tests/           # xUnit state reducer & badge tests
deploy/
  docker-compose.infra.yml         # PostgreSQL 16, Redis 7, MinIO
  vastai/                          # RTX 3090 vLLM (14B-AWQ) & bilingual VI/EN VieNeu-TTS
docs/
  README.md
  architecture.md
```

## Local Quickstart (Zero-Daemon Dev Mode)

1. **Setup Python environment & Protobuf stubs:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -e ".\backend[dev]" -e ".\ai_graph"
   .\.venv\Scripts\python .\backend\scripts\gen_proto.py
   ```

2. **Start Backend (FastAPI `:8000` + gRPC `:50051`):**
   ```powershell
   Copy-Item .env.example .env
   .\.venv\Scripts\uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port 8000
   ```

3. **Start Blazor Web UI (`:5080`):**
   ```powershell
   dotnet run --project frontend\src\Langs.Web
   ```

4. **Run Test Suites:**
   ```powershell
   .\.venv\Scripts\pytest ai_graph\tests backend\tests -v
   dotnet test frontend\Langs.sln -c Release
   ```

5. **Production Infrastructure & Vast.ai RTX 3090:**
   - Start PostgreSQL, Redis, and MinIO: `docker compose -f deploy/docker-compose.infra.yml up -d`
   - Start GPU inference on Vast.ai RTX 3090: `bash deploy/vastai/start_rtx3090.sh`, then set `AI_PROVIDER=vastai` and Vast.ai URLs in `.env`.

## Documentation

- [docs/README.md](./docs/README.md)
- [docs/architecture.md](./docs/architecture.md)
