#!/usr/bin/env bash
# POSIX counterpart of verify.ps1. Uses a throwaway data directory and never loads AI credentials.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
unset GEMINI_API_KEY
(cd "$ROOT/frontend/tldr-frontend" && npm run build && npm run lint && npm test)
DATA="$(mktemp -d)"; trap 'rm -rf "$DATA"' EXIT
export TLDR_DATA_DIR="$DATA"
cd "$ROOT/backend/tldr_backend"
"$PY" manage.py check
"$PY" manage.py makemigrations --check --dry-run
"$PY" manage.py test study --noinput
