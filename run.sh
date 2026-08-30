#!/usr/bin/env bash
# RHOBEAR Finds — one-command launcher (macOS / Linux).
# Creates a local environment, installs, and opens the board + onboarding.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || PY=python

if [ ! -d .venv ]; then
  echo "· creating environment (.venv)…"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
. .venv/bin/activate

echo "· installing RHOBEAR Finds…"
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -e .

PORT="${FINDS_PORT:-8797}"
URL="http://127.0.0.1:${PORT}/"
echo "· starting the board on ${URL}"

# open a browser once the server is up (non-fatal if it can't)
( for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; then
      (command -v xdg-open >/dev/null && xdg-open "$URL") \
        || (command -v open >/dev/null && open "$URL") || true
      break
    fi
    sleep 0.5
  done ) &

exec finds-ui
