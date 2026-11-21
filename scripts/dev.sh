#!/usr/bin/env bash
# Start the ShopperBuddy demo: the HTTP API on :8000 and the Streamlit client on :8501.
# Ctrl+C stops both. Works from any folder.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"   # Streamlit reads .streamlit/config.toml (the theme) from the repo root

API_PORT="${API_PORT:-8000}"
UI_PORT="${UI_PORT:-8501}"
export SHOPPERBUDDY_API_URL="${SHOPPERBUDDY_API_URL:-http://127.0.0.1:${API_PORT}}"

# --app-dir src: import the package from source even if the editable install is not picked up
uv run uvicorn --app-dir src --factory shopperbuddy.api:create_app --host 127.0.0.1 --port "$API_PORT" &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM

echo "API:       $SHOPPERBUDDY_API_URL"
echo "App:       http://localhost:${UI_PORT}"
uv run streamlit run clients/streamlit/app.py --server.port "$UI_PORT" --server.address 127.0.0.1 --server.headless true
