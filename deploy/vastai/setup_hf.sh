#!/usr/bin/env bash
# Hugging Face token & mirror verification for Vast.ai
set -euo pipefail

if [ -z "${HF_TOKEN:-}" ]; then
  echo "[HF] WARNING: HF_TOKEN is not set. Gated models may fail to download."
  echo "[HF] Export it via: export HF_TOKEN=\"hf_xxx\""
else
  export HUGGING_FACE_HUB_TOKEN="${HF_TOKEN}"
  echo "[HF] HF_TOKEN detected."
fi

if [ -n "${HF_ENDPOINT:-}" ]; then
  echo "[HF] Using HF_ENDPOINT=${HF_ENDPOINT}"
fi
