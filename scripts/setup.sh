#!/usr/bin/env bash
# POSIX counterpart of setup.ps1: Python venv, backend deps, frontend deps, local database.
# Usage: scripts/setup.sh [--with-renderer]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ -x backend/.venv/bin/python ] || python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
if [ "${1:-}" = "--with-renderer" ]; then
  backend/.venv/bin/python -m pip install -r backend/requirements-render.txt
  command -v ffmpeg >/dev/null || echo "note: install ffmpeg and espeak-ng (apt-get install ffmpeg espeak-ng libcairo2-dev libpango1.0-dev pkg-config) for local video rendering" >&2
fi
(cd frontend/tldr-frontend && npm ci)
[ -f .env.local ] && set -a && . ./.env.local && set +a
(cd backend/tldr_backend && "$ROOT/backend/.venv/bin/python" manage.py migrate --noinput)
echo "Setup complete. Run scripts/start.sh. AI remains disabled until configured in .env.local."
