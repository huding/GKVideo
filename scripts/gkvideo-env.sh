# Shared environment for GKVideo (source only — do not execute directly).
GKV_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export GKV_VRAM_PROFILE="${GKV_VRAM_PROFILE:-max-gpu}"

PROFILE_FILE="$GKV_ROOT/scripts/profiles/${GKV_VRAM_PROFILE}.env"
if [ -f "$PROFILE_FILE" ]; then
  # shellcheck disable=SC1090
  source "$PROFILE_FILE"
fi

export GKV_PORT="${GKV_PORT:-8100}"
export COMFY_PORT="${COMFY_PORT:-8188}"
export GKV_API_KEY="${GKV_API_KEY:-gkv_dev}"