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
    Graph <--> VastAI["Vast.ai RTX 3090 (vLLM 14B-AWQ + Kokoro-82M)"]
```

| Boundary / Interface | Direction | Contract / Protocol |
|---|---|---|
| Browser <-> Blazor Web Server | Bidirectional | SignalR + HTML/Bootstrap 5 + minimal Vanilla JS interop |
| Blazor Web Server <-> Python Backend | Bidirectional | `protos/tutor_chat.proto` (`TutorChatService` over HTTP/2 gRPC) & REST JSON (`FastAPI`) |
| Python Backend <-> AI Graph | In-process Async | `TutorEngineProtocol` streaming domain events (`Status`, `BubbleDelta`, `TtsReady`, `Pedagogy`, `GuardrailBlock`) |
| AI Graph <-> Vast.ai GPU Worker | Outbound HTTP/2 | OpenAI-compatible vLLM API (`xgrammar` Guided JSON + prefix caching) & Kokoro-82M TTS HTTP API |

---

## 2. Module & Directory Map

| Path | Responsibility | Key Entrypoints |
|---|---|---|
| `protos/` | Shared Protobuf v1 contract for gRPC streaming | `protos/tutor_chat.proto` |
| `backend/` | FastAPI Auth/Media/Conversations, gRPC `StreamTextChat`, DB models & migrations | `backend/app/main.py`, `backend/scripts/gen_proto.py` |
| `ai_graph/` | Directed Fast LangGraph, 3-layer Guardrails, 5-way Content Router, Vast.ai/Mock clients | `ai_graph/langs_graph/workflow.py` |
| `frontend/` | ASP.NET Core Blazor Web App (`.NET 9`) + Bootstrap 5 UI & xUnit tests | `frontend/src/Langs.Web/Program.cs` |
| `deploy/` | Docker Compose infra (`postgres`, `redis`, `minio`) & Vast.ai RTX 3090 startup scripts | `deploy/docker-compose.infra.yml`, `deploy/vastai/docker-compose.vastai.yml` |
| `docs/` | Public technical documentation | `docs/README.md`, `docs/architecture.md` |

---

## 3. Core Data & Execution Flow (Phase 1 Text Chat)

1. User authenticates via Blazor SSR auth endpoints (`/auth/login-submit`), storing JWT claims in an encrypted ASP.NET cookie.
2. User submits a message in Blazor Chat UI -> `TutorGrpcClient` opens `StreamTextChat` over persistent HTTP/2 `GrpcChannel` with `Authorization: Bearer <jwt>`.
3. `JwtAuthInterceptor` validates the token against `TokenSessionCache` (`< 1ms`) and injects `user_id`; `TutorChatServicer` persists the user message.
4. `ai_graph` emits `READING`, runs Layer 1 Input Guardrails (`< 20ms`) and Layer 2 Content & Intent Classification (`TRANSLATE`, `DAILY_TALK`, `LANGUAGE_QA`, `OFF_TOPIC_TASK`, `SENSITIVE_TOPIC`). Blocked inputs return a static standard message at `0ms` 14B LLM cost.
5. Clean inputs emit `THINKING` and fan out concurrently:
   - **Branch A:** Streams primary reply tokens guarded live by Layer 3 Output Guardrail, then synthesizes TTS sample audio (`Kokoro-82M`).
   - **Branch B:** Generates structured `PedagogyMetadata` (`vietnamese_hint`, `correction_card`, `suggested_replies`) via vLLM Guided JSON (`xgrammar`).
6. Backend streams `ChatStreamEvent` payloads back to Blazor UI and persists assistant output + `ttft_ms`.

---

## 4. Key Architectural Decisions & Contracts

- **Ultra-Low Latency Parallel Fan-out:** Primary reply streams immediately (`200–350ms` TTFT target) while structured pedagogy cards run in parallel rather than blocking on a single monolithic JSON generation.
- **No jQuery in Blazor:** Blazor manages DOM diffs via RenderTree; UI state updates use pure C# + Bootstrap 5 + minimal Vanilla JS interop.
- **Zero-Daemon Local Dev & Test Support:** Production uses PostgreSQL 16, Redis, MinIO, and Vast.ai RTX 3090; local/CI tests run cleanly with `sqlite+aiosqlite`, in-memory TTL cache, local disk audio store, and `MockDevAiClient`.

---

## 5. Build, Test & Verification

- **Backend & AI Graph Tests:** _Populated during Sprint 01_
- **Frontend Build & Tests:** _Populated during Sprint 01_
