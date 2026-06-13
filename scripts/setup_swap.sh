#!/usr/bin/env bash
# Increase Swap size on Linux dynamically. Requires sudo privileges.
set -euo pipefail

SWAP_PATH="/swapfile"
SWAP_SIZE_GB=48

echo ">> GKVideo Swap configuration utility"
echo ">> Target Swap Size: ${SWAP_SIZE_GB} GB"
echo ">> Active swaps:"
swapon --show || echo "No active swaps"

if [ "$EUID" -ne 0 ]; then
  echo ">> ERROR: This script must be run as root (sudo bash scripts/setup_swap.sh)." >&2
  exit 1
fi

echo ">> Disabling old swapfile..."
swapoff "$SWAP_PATH" || true

echo ">> Allocating ${SWAP_SIZE_GB}GB space for swap at ${SWAP_PATH}..."
# Use fallocate (fast) or dd (reliable on all filesystems)
if ! fallocate -l "${SWAP_SIZE_GB}G" "$SWAP_PATH" 2>/dev/null; then
  echo ">> fallocate failed, falling back to dd (this may take a minute)..."
  dd if=/dev/zero of="$SWAP_PATH" bs=1G count="$SWAP_SIZE_GB" status=progress
fi

echo ">> Securing swapfile permissions..."
chmod 600 "$SWAP_PATH"

echo ">> Formatting swapfile..."
mkswap "$SWAP_PATH"

echo ">> Activating swapfile..."
swapon "$SWAP_PATH"

echo ">> Setting optimal swappiness (10)..."
sysctl vm.swappiness=10

# Add/Verify entry in /etc/fstab for persistence
if ! grep -q "$SWAP_PATH" /etc/fstab; then
  echo "$SWAP_PATH none swap sw 0 0" >> /etc/fstab
fi

echo ">> Swap setup complete. Current memory status:"
free -h
