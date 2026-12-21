# Architecture — `langs`

> **Living Architecture Document** — Last Updated: `2026-12-07`  
> High-level overview of system boundaries, module responsibilities, data/execution flows, and key contracts.

---

## 1. System Context & Boundaries

```mermaid
flowchart LR
    Browser["Browser (Blazor Interactive Server + Bootstrap 5)"] <-->|"SignalR WebSocket"| Web["frontend/ (.NET 9 Blazor Server)"]
    Web <-->|"gRPC HTTP/2 Stream"| Backend["backend/ (FastAPI + grpc.aio)"]
    Web <-->|"REST JSON (Auth / History / Media)"| Backend
    Backend <--> Graph["ai_graph/ (Fast LangGraph + 3-Layer Guardrails)"]
    Backend <--> Store["PostgreSQL / Redis / MinIO (or Local Fallbacks)"]
    Graph <--> VastAI["Vast.ai RTX 3090 (vLLM 14B-AWQ + VieNeu-TTS VI/EN)"]
```

| Boundary / Interface | Direction | Contract / Protocol |
|---|---|---|
| Browser <-> Blazor Web Server | Bidirectional | SignalR + HTML/Bootstrap 5 + minimal Vanilla JS interop (`chat-interop.js`) |
| Blazor Web Server <-> Python Backend | Bidirectional | `protos/tutor_chat.proto` (`TutorChatService.StreamTextChat` over persistent HTTP/2 `GrpcChannel`) & FastAPI REST (`/api/v1/*`) |
| Python Backend <-> AI Graph | In-process Async | `TutorEngineProtocol` (`LangsTutorEngine`) yielding `StatusEvent`, `BubbleDeltaEvent`, `TtsReadyEvent`, `PedagogyEvent`, `GuardrailBlockEvent` |
| AI Graph <-> Vast.ai GPU Worker | Outbound HTTP | OpenAI-compatible vLLM API (`Qwen/Qwen2.5-14B-Instruct-AWQ`, `--enable-prefix-caching`) & bilingual `VieNeu-TTS` (VI+EN) FastAPI server (`deploy/vastai/tts_server.py`) |

---

## 2. Module & Directory Map

| Path | Responsibility | Key Entrypoints |
|---|---|---|
| `protos/` | Shared Protobuf v1 contract for gRPC streaming (`StreamTextChat`, Phase 2 `StreamVoiceChat`) | `protos/tutor_chat.proto` |
| `backend/` | FastAPI Auth/Conversations/Media/Health, SQLAlchemy 2.0 + Alembic migrations, `grpc.aio` JWT interceptor & servicer, RAM-cached AudioStore | `backend/app/main.py`, `backend/scripts/gen_proto.py` |
| `ai_graph/` | Directed Fast LangGraph, 3-layer Guardrails, 5-way Content Router, sliding-window trimmer, Vast.ai/Mock clients | `ai_graph/langs_graph/workflow.py` |
| `frontend/` | ASP.NET Core Blazor Web App (`.NET 9`, Cookie+JWT SSR auth, Bootstrap 5 components) & xUnit reducer tests | `frontend/src/Langs.Web/Program.cs`, `frontend/Langs.sln` |
| `deploy/` | Docker Compose infra (`postgres`, `redis`, `minio`) & Vast.ai RTX 3090 deployment manifests | `deploy/docker-compose.infra.yml`, `deploy/vastai/docker-compose.vastai.yml` |
| `docs/` | Public technical documentation | `docs/README.md`, `docs/architecture.md` |

---

## 3. Core Data & Execution Flow (Phase 1 Text Chat)

1. User signs in via Blazor SSR endpoints (`/auth/login-submit` or `/auth/register-submit`), which call FastAPI `/api/v1/auth/*` and store user claims + JWT in an encrypted ASP.NET authentication cookie.
2. User submits text in `Chat.razor` -> `TutorGrpcClient` invokes `StreamTextChat` over a singleton HTTP/2 `GrpcChannel` with `Authorization: Bearer <jwt>`.
3. `JwtAuthInterceptor` validates the JWT signature and checks `TokenSessionCache` (Redis or in-memory TTL fallback) in `< 1ms`, rejecting revoked/invalid tokens with `UNAUTHENTICATED`.
4. `TutorChatServicer` verifies conversation ownership, persists the user `Message`, loads up to the 8 most recent unblocked turns, and invokes `LangsTutorEngine.stream_text_turn`.
5. `ai_graph` emits `READING`, runs **Layer 1 Input Guardrails** (`PROMPT_INJECTION_SYSTEM_PROBE`, `CYBERCRIME_ILLEGAL_ACT`, `NSFW_TOXIC_UNSAFE`, `SENSITIVE_PII` — distinguishing exploit requests from objective translation mentions) and **Layer 2 5-way Content Router** (`TRANSLATE`, `DAILY_TALK`, `LANGUAGE_QA`, `OFF_TOPIC_TASK`, `SENSITIVE_TOPIC`). Blocked inputs immediately return a static standard message at `0` 14B LLM tokens.
6. Allowed inputs emit `THINKING` and fan out concurrently via `asyncio.create_task`:
   - **Branch A:** Streams primary reply tokens live (guarded by **Layer 3 `OutputStreamGuard`**), then synthesizes sample WAV audio via bilingual `VieNeu-TTS` (`POST /v1/audio/speech`) and caches it in `AudioStore` (15-min hot RAM cache + MinIO/local disk).
   - **Branch B:** Generates structured `PedagogySchema` (`vietnamese_hint`, `has_mistake`, `correction_card`, `suggested_replies`) via vLLM `xgrammar` guided JSON.
7. Blazor `ChatTurnStateReducer` applies each `ChatStreamEvent` to render `Reading...`/`Thinking...`, streaming text bubbles, TTS replay button, hidden-by-default Vietnamese hint toggle, `CorrectionCardView`, `PronunciationBadgeView`, and clickable `SuggestedRepliesBar`.

---

## 4. Key Architectural Decisions & Contracts

- **Ultra-Low Latency Parallel Fan-out:** Primary reply streams immediately while structured pedagogy cards generate concurrently; history is capped at a sliding window of 8 messages so prompt tokens stay constant.
- **No jQuery in Blazor:** Blazor manages DOM diffs via RenderTree; UI state updates use pure C# + Bootstrap 5 + minimal Vanilla JS interop (`scrollToBottom`, `playAudio`).
- **Zero-Daemon Local Dev & Test Support:** Production targets PostgreSQL 16, Redis, MinIO, and Vast.ai RTX 3090; local/CI tests run cleanly with `sqlite+aiosqlite`, in-memory TTL cache, local disk audio store, and `MockDevAiClient`.

---

## 5. Build, Test & Verification

- **Python (`ai_graph` + `backend`) Tests:** `d:\langs\.venv\Scripts\pytest.exe d:\langs\ai_graph\tests d:\langs\backend\tests -v`
- **Protobuf Codegen (Python):** `d:\langs\.venv\Scripts\python.exe d:\langs\backend\scripts\gen_proto.py`
- **.NET Blazor Build & xUnit Tests:**
  - `dotnet build d:\langs\frontend\Langs.sln -c Release`
  - `dotnet test d:\langs\frontend\Langs.sln -c Release --no-build`
