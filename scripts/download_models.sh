#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
COMFY="$ROOT/ComfyUI"

if [ ! -d "$COMFY/venv" ]; then
  echo "ComfyUI venv missing. Run scripts/install_comfyui.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$COMFY/venv/bin/activate"
pip install -q huggingface_hub

exec python3 scripts/download_models.py --profile "${1:-safe}"
