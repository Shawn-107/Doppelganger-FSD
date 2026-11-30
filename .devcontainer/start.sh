#!/usr/bin/env bash
# Runs every time the Codespace starts: serves the API and the built frontend on port 8000.
set -euo pipefail
cd "$(dirname "$0")/../backend"
if curl --silent --fail http://127.0.0.1:8000/api/health >/dev/null; then
  echo "The app is already running on port 8000."
  exit 0
fi
# setsid keeps the server running after this script finishes.
setsid nohup python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 >/tmp/doppelganger.log 2>&1 </dev/null &
if curl --silent --fail --retry 60 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/api/health >/dev/null; then
  echo "The app is running on port 8000."
else
  echo "The app did not start. Log:" && cat /tmp/doppelganger.log && exit 1
fi
