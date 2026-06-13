#!/usr/bin/env bash
# Cài / gỡ systemd user units (chỉ chạy MỘT LẦN từ thư mục project).
# Sau khi install, dùng systemctl ở bất kỳ đâu — không cần cd vào GKVideo.
#
#   /mnt/Tools/Web/GKVideo/scripts/service.sh install
#   /mnt/Tools/Web/GKVideo/scripts/service.sh uninstall
#
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
LOG_DIR="$ROOT/storage/logs"

_install_units() {
  mkdir -p "$UNIT_DIR" "$LOG_DIR"
  touch "$LOG_DIR/comfyui.log" "$LOG_DIR/app.log"
  for f in gkvideo-comfyui.service gkvideo-app.service gkvideo.service; do
    sed "s|@GKV_ROOT@|$ROOT|g" "$ROOT/scripts/systemd/$f" >"$UNIT_DIR/$f"
  done
  systemctl --user daemon-reload
  systemctl --user disable --now gkvideo.target 2>/dev/null || true
  rm -f "$UNIT_DIR/gkvideo.target"
  systemctl --user enable gkvideo.service
  systemctl --user daemon-reload
  echo ""
  echo "Đã cài GKVideo user service."
  echo ""
  echo "Từ giờ chạy ở BẤT KỲ ĐÂU (không cần cd vào thư mục):"
  echo "  systemctl --user start gkvideo"
  echo "  systemctl --user stop gkvideo"
  echo "  systemctl --user restart gkvideo"
  echo "  systemctl --user status gkvideo"
  echo "  journalctl --user -u gkvideo-comfyui -u gkvideo-app -f"
  echo ""
  echo "Log file: $LOG_DIR/"
  if ! loginctl show-user "$(whoami)" -p Linger 2>/dev/null | grep -q 'Linger=yes'; then
    echo "Tip: loginctl enable-linger $USER  — giữ service sau khi logout"
  fi
}

_uninstall_units() {
  systemctl --user disable --now gkvideo.service 2>/dev/null || true
  systemctl --user disable --now gkvideo-app.service gkvideo-comfyui.service 2>/dev/null || true
  rm -f "$UNIT_DIR/gkvideo-comfyui.service" "$UNIT_DIR/gkvideo-app.service" "$UNIT_DIR/gkvideo.service" "$UNIT_DIR/gkvideo.target"
  systemctl --user daemon-reload
  echo ">> Đã gỡ GKVideo user units"
}

case "${1:-}" in
  install)   _install_units ;;
  uninstall) _uninstall_units ;;
  *)
    echo "Usage: $0 install|uninstall" >&2
    echo "(Sau install: systemctl --user start gkvideo)" >&2
    exit 1
    ;;
esac