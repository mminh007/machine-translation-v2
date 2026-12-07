#!/usr/bin/env bash
set -euo pipefail

# Vast.ai RTX 3090 (24GB VRAM) startup script for Qwen2.5-14B-Instruct-AWQ + Kokoro-82M TTS
# Recommended instance region: Japan / Korea / Taiwan / Singapore (< 60ms ping from Vietnam)

echo "[langs] Checking GPU VRAM..."
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[langs] Launching vLLM (14B-AWQ, prefix caching + xgrammar) and Kokoro-82M TTS..."
docker compose -f docker-compose.vastai.yml up -d

echo "[langs] Waiting for vLLM OpenAI API on :8001..."
until curl -sf http://localhost:8001/v1/models > /dev/null; do
  sleep 3
done

echo "[langs] Vast.ai RTX 3090 AI stack is ready!"
