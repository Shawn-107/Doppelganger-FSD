#!/usr/bin/env bash
# Runs once, when the Codespace is created.
set -euo pipefail
pip install --user -r backend/requirements.txt
cd frontend
npm ci
npm run build
