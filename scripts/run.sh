#!/usr/bin/env bash
# Internal runner for systemd (and debugging). Use scripts/service.sh to manage services.
set -euo pipefail
# shellcheck disable=SC1091
source "$(dirname "$0")/gkvideo-env.sh"

CMD="${1:-}"
COMFY="$GKV_ROOT/ComfyUI"

_run_comfyui() {
  if [ ! -d "$COMFY/venv" ]; then
    echo "ComfyUI venv missing. Run: scripts/install_comfyui.sh" >&2
    exit 1
  fi
  # shellcheck disable=SC1091
  source "$COMFY/venv/bin/activate"

  if [ "${LTX_TRANSFORMER:-}" = "LTX-2.3-distilled-Q4_K_S.gguf" ] \
     && [ ! -f "$COMFY/models/diffusion_models/LTX-2.3-distilled-Q4_K_S.gguf" ]; then
    export LTX_TRANSFORMER=LTX-2.3-distilled-Q3_K_S.gguf
  fi
  if [ "${LTX_CLIP_GEMMA:-}" = "gemma-3-12b-it-Q4_K_M.gguf" ] \
     && [ ! -f "$COMFY/models/text_encoders/gemma-3-12b-it-Q4_K_M.gguf" ]; then
    export LTX_CLIP_GEMMA=gemma-3-12b-it-Q3_K_M.gguf
  fi

  # shellcheck disable=SC2206
  EXTRA=( ${COMFY_EXTRA_ARGS:-} )
  cd "$COMFY"
  exec python main.py \
    --listen 127.0.0.1 \
    --port "${COMFY_PORT}" \
    --cache-classic \
    --use-pytorch-cross-attention \
    "${EXTRA[@]}"
}

_run_app() {
  if [ ! -d "$GKV_ROOT/backend/venv" ]; then
    python3 -m venv "$GKV_ROOT/backend/venv"
  fi
  # shellcheck disable=SC1091
  source "$GKV_ROOT/backend/venv/bin/activate"
  pip install -q -r "$GKV_ROOT/backend/requirements.txt"
  cd "$GKV_ROOT/backend"
  exec uvicorn app.main:app --host 0.0.0.0 --port "${GKV_PORT}"
}

case "$CMD" in
  comfyui) _run_comfyui ;;
  app)     _run_app ;;
  *)
    echo "Usage: $0 comfyui|app" >&2
    exit 1
    ;;
esac