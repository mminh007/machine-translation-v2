#!/usr/bin/env bash
# Native vLLM server startup for Vast.ai RTX 3090 (24GB VRAM) — no Docker
set -euo pipefail

MODEL="${VLLM_MODEL:-Qwen/Qwen2.5-14B-Instruct-AWQ}"
PORT="${VLLM_PORT:-8001}"
GPU_UTIL="${VLLM_GPU_UTIL:-0.65}"
MAX_LEN="${VLLM_MAX_LEN:-4096}"
KV_DTYPE="${KV_CACHE_DTYPE:-auto}"

echo "[vLLM] Starting $MODEL on :$PORT (gpu-util=$GPU_UTIL, max-len=$MAX_LEN, kv-dtype=$KV_DTYPE)..."

vllm serve "$MODEL" \
  --host 0.0.0.0 \
  --port "$PORT" \
  --dtype float16 \
  --quantization awq_marlin \
  --kv-cache-dtype "$KV_DTYPE" \
  --max-model-len "$MAX_LEN" \
  --gpu-memory-utilization "$GPU_UTIL" \
  --enable-prefix-caching \
  --guided-decoding-backend xgrammar \
  --served-model-name "$MODEL" "$(basename "$MODEL")"
