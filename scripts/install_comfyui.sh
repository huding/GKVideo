#!/usr/bin/env bash
# Installs ComfyUI + the LTX-Video custom nodes + VideoHelperSuite into ./ComfyUI.
# Idempotent: safe to re-run. Uses a dedicated venv at ComfyUI/venv.
set -euo pipefail
cd "$(dirname "$0")/.."   # project root: /mnt/Tools/Web/GKVideo
ROOT="$(pwd)"
COMFY="$ROOT/ComfyUI"

echo ">> Project root: $ROOT"

if [ ! -d "$COMFY/.git" ]; then
  echo ">> Cloning ComfyUI..."
  git clone https://github.com/comfyanonymous/ComfyUI.git "$COMFY"
else
  echo ">> ComfyUI exists, pulling latest..."
  git -C "$COMFY" pull --ff-only || true
fi

# --- Python venv for ComfyUI ---
if [ ! -d "$COMFY/venv" ]; then
  echo ">> Creating ComfyUI venv..."
  python3 -m venv "$COMFY/venv"
fi
# shellcheck disable=SC1091
source "$COMFY/venv/bin/activate"
pip install --upgrade pip wheel

echo ">> Installing PyTorch (CUDA 12.1 wheels)..."
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121

echo ">> Installing ComfyUI requirements..."
pip install -r "$COMFY/requirements.txt"

# --- Custom nodes ---
CN="$COMFY/custom_nodes"
mkdir -p "$CN"
clone_node () {
  local url="$1" dir="$2"
  if [ ! -d "$CN/$dir/.git" ]; then
    echo ">> Cloning custom node: $dir"
    git clone "$url" "$CN/$dir"
  else
    git -C "$CN/$dir" pull --ff-only || true
  fi
  if [ -f "$CN/$dir/requirements.txt" ]; then
    pip install -r "$CN/$dir/requirements.txt" || true
  fi
}

# LTX-Video nodes (LTXVConditioning, EmptyLTXVLatentVideo, LTXVImgToVideo, etc.)
clone_node https://github.com/Lightricks/ComfyUI-LTXVideo.git ComfyUI-LTXVideo
# Video combine / save with audio muxing (VHS_VideoCombine)
clone_node https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git ComfyUI-VideoHelperSuite
# ComfyUI-GGUF for GGUF model loading support
clone_node https://github.com/city96/ComfyUI-GGUF.git ComfyUI-GGUF
# ComfyUI-Manager (handy for resolving any remaining missing nodes via UI)
clone_node https://github.com/ltdrdata/ComfyUI-Manager.git ComfyUI-Manager

deactivate
echo ">> ComfyUI install complete."
echo ">> Next: scripts/download_models.sh   then   scripts/start_comfyui.sh"
