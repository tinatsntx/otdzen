#!/bin/zsh
# Start the OTDZEN API and web app for local iOS development.
set -euo pipefail
cd "$(dirname "$0")/../.."

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"

echo "Starting API on :$API_PORT"
node tools/run-python.cjs -m uvicorn services.api.main:app --host 0.0.0.0 --port "$API_PORT" &
API_PID=$!
# run-python.cjs stays in front of uvicorn, so stop the interpreter too.
trap 'pkill -P "$API_PID" 2>/dev/null || true; kill "$API_PID" 2>/dev/null || true' EXIT

echo "Starting web on :$WEB_PORT"
cd apps/web && pnpm exec next dev --port "$WEB_PORT"
