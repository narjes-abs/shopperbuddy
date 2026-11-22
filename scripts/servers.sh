#!/usr/bin/env bash
# Start, stop or check the ShopperBuddy dev servers in the background.
#
#   scripts/servers.sh start|stop|restart|status [api|ui|all]    (default: all)
#
# Same commands, ports and env as scripts/dev.sh (API_PORT, UI_PORT, SHOPPERBUDDY_API_URL).
# Pid files and logs live in data/run/ (git-ignored). Works from any folder and is idempotent:
# start on a running server and stop on a stopped one do nothing.
# A server counts as "running" when something listens on its port, whoever started it.
# stop therefore ends whatever listens on that port (also a server started in a terminal).
# Exit code of status for one server: 0 running, 1 stopped.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="${SHOPPERBUDDY_RUN_DIR:-$ROOT/data/run}"
API_PORT="${API_PORT:-8000}"
UI_PORT="${UI_PORT:-8501}"
export SHOPPERBUDDY_API_URL="${SHOPPERBUDDY_API_URL:-http://127.0.0.1:${API_PORT}}"
START_WAIT="${START_WAIT:-30}"   # seconds to wait for a port to open

# Apps launched from the menu bar get a minimal PATH; add the usual places for uv.
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

usage() {
  echo "usage: $(basename "$0") start|stop|restart|status [api|ui|all]" >&2
  exit 2
}

port_of() { case "$1" in api) echo "$API_PORT" ;; ui) echo "$UI_PORT" ;; esac; }

listeners() { lsof -nP -ti "TCP:$(port_of "$1")" -sTCP:LISTEN 2>/dev/null || true; }

is_running() { [ -n "$(listeners "$1")" ]; }

pid_file() { echo "$RUN_DIR/$1.pid"; }
log_file() { echo "$RUN_DIR/$1.log"; }
forget_pid() { if [ -e "$(pid_file "$1")" ]; then : >"$(pid_file "$1")"; fi; }   # empty file = no pid

start_one() {
  local name="$1" port
  port="$(port_of "$name")"
  if is_running "$name"; then
    echo "$name: already running on :$port"
    return 0
  fi
  command -v uv >/dev/null 2>&1 || { echo "$name: uv not found on PATH" >&2; return 1; }
  mkdir -p "$RUN_DIR"
  cd "$ROOT" || return 1   # Streamlit reads .streamlit/config.toml (the theme) from the repo root
  case "$name" in
    api)
      # --app-dir src: import the package from source even if the editable install is not picked up
      nohup uv run uvicorn --app-dir src --factory shopperbuddy.api:create_app \
        --host 127.0.0.1 --port "$port" >"$(log_file api)" 2>&1 </dev/null &
      ;;
    ui)
      nohup uv run streamlit run clients/streamlit/app.py \
        --server.port "$port" --server.address 127.0.0.1 --server.headless true \
        >"$(log_file ui)" 2>&1 </dev/null &
      ;;
  esac
  echo $! >"$(pid_file "$name")"
  disown 2>/dev/null || true
  local i
  for ((i = 0; i < START_WAIT * 2; i++)); do
    if is_running "$name"; then
      echo "$name: started on :$port"
      return 0
    fi
    kill -0 "$(cat "$(pid_file "$name")")" 2>/dev/null || break   # process died early
    sleep 0.5
  done
  echo "$name: did not start, see $(log_file "$name")" >&2
  return 1
}

stop_one() {
  local name="$1" pids pf i
  pf="$(pid_file "$name")"
  pids="$(listeners "$name")"
  if [ -z "$pids" ]; then
    forget_pid "$name"
    echo "$name: not running"
    return 0
  fi
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  # The pid file holds the `uv run` wrapper; end it too in case it is still alive.
  if [ -s "$pf" ]; then kill "$(cat "$pf")" 2>/dev/null || true; fi
  for ((i = 0; i < 20; i++)); do
    is_running "$name" || break
    sleep 0.25
  done
  if is_running "$name"; then
    # shellcheck disable=SC2046
    kill -9 $(listeners "$name") 2>/dev/null || true
    sleep 0.5
  fi
  forget_pid "$name"
  if is_running "$name"; then
    echo "$name: could not stop" >&2
    return 1
  fi
  echo "$name: stopped"
}

status_one() {
  local name="$1" port pids
  port="$(port_of "$name")"
  pids="$(listeners "$name" | tr '\n' ' ')"
  if [ -n "$pids" ]; then
    echo "$name: running on :$port (pid ${pids% })"
    return 0
  fi
  echo "$name: stopped (:$port)"
  return 1
}

cmd="${1:-}"
target="${2:-all}"
case "$target" in
  api) names=(api) ;;
  ui) names=(ui) ;;
  all) names=(api ui) ;;
  *) usage ;;
esac

rc=0
case "$cmd" in
  start) for n in "${names[@]}"; do start_one "$n" || rc=1; done ;;
  stop) for n in "${names[@]}"; do stop_one "$n" || rc=1; done ;;
  restart)
    for n in "${names[@]}"; do stop_one "$n" || rc=1; done
    for n in "${names[@]}"; do start_one "$n" || rc=1; done
    ;;
  status) for n in "${names[@]}"; do status_one "$n" || rc=1; done ;;
  *) usage ;;
esac
exit "$rc"
