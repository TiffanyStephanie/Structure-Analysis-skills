#!/usr/bin/env sh
set -eu

PORT="${1:-5173}"
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
VIEWER_DIR="$ROOT_DIR/web-viewer"

if ! command -v node >/dev/null 2>&1; then
  echo "Node.js was not found on PATH. Install Node.js 20 or newer." >&2
  exit 1
fi

if ! command -v pnpm >/dev/null 2>&1; then
  echo "pnpm was not found on PATH. Install pnpm 11.7.0 or enable Corepack." >&2
  exit 1
fi

cd "$VIEWER_DIR"
pnpm install --frozen-lockfile
pnpm run dev -- --host 127.0.0.1 --port "$PORT"
