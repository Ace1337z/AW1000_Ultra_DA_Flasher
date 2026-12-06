#!/usr/bin/env bash
# AW1000 Ultra DA Web Flasher — launcher
# Usage:
#   ./run.sh /path/to/mtkclient /path/to/DA.bin /path/to/preloader.img [port]
set -euo pipefail

WORKDIR="${1:?mtkclient workdir (dir containing mtk.py)}"
LOADER="${2:?DA.bin path}"
PRELOADER="${3:?preloader.img path}"
PORT="${4:-8080}"

cd "$(dirname "$0")"

# deps on PYTHONPATH for mtkclient vendor libs (adjust if yours differ)
export PYTHONPATH="${PYTHONPATH:-}"

exec python3 server.py \
  --workdir "$WORKDIR" \
  --loader "$LOADER" \
  --preloader "$PRELOADER" \
  --host 127.0.0.1 \
  --port "$PORT"
