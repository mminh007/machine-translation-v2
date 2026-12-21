#!/usr/bin/env bash
# Native bilingual (Vietnamese + English) VieNeu-TTS server startup for Vast.ai — no Docker.
# Runs in an isolated CPU/ONNX virtualenv (/root/tts-venv) so it uses 0 MiB VRAM
# and never conflicts with vLLM's Python/PyTorch environment.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${TTS_PORT:-8002}"
HOST="${TTS_HOST:-0.0.0.0}"
TTS_VENV="${TTS_VENV:-/root/tts-venv}"

if [ ! -f "$SCRIPT_DIR/tts_server.py" ]; then
  echo "[TTS] ERROR: $SCRIPT_DIR/tts_server.py not found."
  echo "[TTS] Upload both start_tts.sh and tts_server.py to the same directory (e.g. /root/)."
  exit 1
fi

if ! command -v espeak-ng >/dev/null 2>&1; then
  echo "[TTS] Installing system dependency: espeak-ng..."
  apt-get update -qq
  apt-get install -y -qq espeak-ng
fi

if [ ! -x "$TTS_VENV/bin/uvicorn" ]; then
  echo "[TTS] Bootstrapping isolated virtualenv at $TTS_VENV (CPU/ONNX, 0 MiB VRAM)..."
  python3 -m venv "$TTS_VENV"
  "$TTS_VENV/bin/pip" install --no-cache-dir --upgrade pip
  "$TTS_VENV/bin/pip" install --no-cache-dir vieneu fastapi uvicorn
fi

echo "[TTS] Starting VieNeu-TTS (VI + EN) on ${HOST}:${PORT}..."
exec "$TTS_VENV/bin/uvicorn" tts_server:app --app-dir "$SCRIPT_DIR" --host "$HOST" --port "$PORT"
