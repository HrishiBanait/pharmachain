#!/usr/bin/env bash
# Starts the backend for local development. Requires the ml/.venv environment and a running bridge.
#   export BRIDGE_TOKEN=<same token as the bridge>; ./backend/run-dev.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
: "${BRIDGE_TOKEN:?set BRIDGE_TOKEN to the value the bridge was started with}"
export PYTHONPATH="src:../ml/src"
export PHARMACHAIN_DEV_AUTH="${PHARMACHAIN_DEV_AUTH:-1}"
exec uvicorn --factory pharmaback.main:create --host 127.0.0.1 --port "${PORT:-8000}"
