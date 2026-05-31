#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BOT_DIR="$ROOT_DIR/python-bot"
BOT_PORT="${BOT_PORT:-8000}"
FE_PORT="${FE_PORT:-3000}"
BOT_API_BASE="${NEXT_PUBLIC_BOT_API_BASE:-http://127.0.0.1:${BOT_PORT}}"

if [[ -x "$BOT_DIR/.venv/Scripts/python.exe" ]]; then
  PYTHON="$BOT_DIR/.venv/Scripts/python.exe"
elif [[ -x "$BOT_DIR/.venv/bin/python" ]]; then
  PYTHON="$BOT_DIR/.venv/bin/python"
else
  echo "Missing Python venv. Create it first in python-bot/.venv and install requirements.txt."
  exit 1
fi

cleanup() {
  echo
  echo "Stopping local services..."
  if [[ -n "${BE_PID:-}" ]]; then kill "$BE_PID" 2>/dev/null || true; fi
  if [[ -n "${FE_PID:-}" ]]; then kill "$FE_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT INT TERM

echo "Starting Python BE on http://127.0.0.1:${BOT_PORT}"
(
  cd "$BOT_DIR"
  "$PYTHON" -m uvicorn app:app --host 127.0.0.1 --port "$BOT_PORT"
) &
BE_PID=$!

echo "Starting React FE on http://127.0.0.1:${FE_PORT}"
(
  cd "$ROOT_DIR"
  NEXT_PUBLIC_BOT_API_BASE="$BOT_API_BASE" npm run dev -- --hostname 127.0.0.1 --port "$FE_PORT"
) &
FE_PID=$!

echo
echo "Python BE: http://127.0.0.1:${BOT_PORT}"
echo "React FE : http://127.0.0.1:${FE_PORT}"
echo "Press Ctrl+C to stop both."
echo

wait "$BE_PID" "$FE_PID"
