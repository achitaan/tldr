#!/usr/bin/env bash
# POSIX counterpart of start.ps1: API (8765), job worker, and Vite (5173), all loopback-only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/backend/.venv/bin/python"
[ -x "$PY" ] || { echo "Run scripts/setup.sh --with-renderer first." >&2; exit 1; }
if [ -f "$ROOT/.env.local" ]; then
  # Same rule as start.ps1: plain NAME=value lines only, never shell code.
  grep -Evq '^\s*(#.*|[A-Z_][A-Z_0-9]*=.*|)$' "$ROOT/.env.local" && { echo "Invalid .env.local entry. Use NAME=value without shell commands." >&2; exit 1; }
  set -a; . "$ROOT/.env.local"; set +a
fi
LOGS="$ROOT/artifacts/logs"; mkdir -p "$LOGS"
PIDS=()
cleanup() { for pid in "${PIDS[@]:-}"; do [ -n "$pid" ] && kill "$pid" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM
cd "$ROOT/backend/tldr_backend"
"$PY" manage.py migrate --noinput
"$PY" manage.py runserver 127.0.0.1:8765 --noreload >"$LOGS/api.log" 2>&1 & PIDS+=($!)
"$PY" manage.py study_worker >"$LOGS/worker.log" 2>&1 & PIDS+=($!)
cd "$ROOT/frontend/tldr-frontend"
TLDR_BACKEND_PORT=8765 node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort >"$LOGS/web.log" 2>&1 & PIDS+=($!)
echo "TLDR: http://127.0.0.1:5173  |  Static demo: http://127.0.0.1:5173/?demo=1"
echo "Keep this terminal open. Ctrl+C stops these three processes. Logs: artifacts/logs"
while true; do
  for pid in "${PIDS[@]}"; do kill -0 "$pid" 2>/dev/null || { echo "A TLDR process exited. See logs in $LOGS." >&2; exit 1; }; done
  sleep 1
done
