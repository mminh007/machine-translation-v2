#!/usr/bin/env bash
# Native Kokoro-82M TTS server startup for Vast.ai RTX 3090 — no Docker
# Run AFTER start_vllm.sh is healthy so VRAM allocation does not conflict.
set -euo pipefail

PORT="${TTS_PORT:-8002}"
HOST="${TTS_HOST:-0.0.0.0}"
KOKORO_DIR="${KOKORO_DIR:-/root/Kokoro-FastAPI}"

echo "[TTS] Starting Kokoro-82M on ${HOST}:${PORT}..."

if [ ! -d "$KOKORO_DIR" ]; then
  echo "[TTS] ERROR: $KOKORO_DIR not found."
  echo "[TTS] Install once with: git clone https://github.com/remsky/Kokoro-FastAPI.git $KOKORO_DIR && cd $KOKORO_DIR && pip install -e ."
  exit 1
fi

cd "$KOKORO_DIR"
export USE_GPU=true
uvicorn api.src.main:app --host "$HOST" --port "$PORT"
