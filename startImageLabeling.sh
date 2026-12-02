#!/usr/bin/env bash
# Start ImageLabeling, restarting it when an instance is already running.
# Usage: ./startImageLabeling.sh [--foreground]
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

HOST=${LABEL_HOST:-127.0.0.1}
PORT=${LABEL_PORT:-8788}
LOG_FILE=${LABEL_LOG_FILE:-$ROOT/data/server.log}
PID_FILE=${LABEL_PID_FILE:-$ROOT/data/server.pid}
CONFIG_FILE=${LABEL_CONFIG_FILE:-$HOME/.imagelabeling/model.env}

FOREGROUND=0
case "${1:-}" in
  -f|--foreground) FOREGROUND=1 ;;
  -h|--help)
    echo "usage: $0 [--foreground]"
    echo "  env: LABEL_HOST (default 127.0.0.1), LABEL_PORT (default 8788), LABEL_LOG_FILE, LABEL_PID_FILE"
    exit 0
    ;;
  "") ;;
  *) echo "unknown option: $1" >&2; exit 2 ;;
esac

if [ -f "$CONFIG_FILE" ]; then
  set -a
  . "$CONFIG_FILE"
  set +a
fi
: "${LABEL_MODEL_REMOTE_ENABLED:=false}"
export LABEL_MODEL_REMOTE_ENABLED
export PYTHONUNBUFFERED=1

if [ -x .venv/bin/python ] && .venv/bin/python -c 'import PIL' >/dev/null 2>&1; then
  PYTHON=.venv/bin/python
elif python3 -c 'import PIL' >/dev/null 2>&1; then
  PYTHON=python3
else
  if [ ! -x .venv/bin/python ]; then
    echo "[setup] creating .venv"
    python3 -m venv .venv
  fi
  .venv/bin/python -m pip install -r requirements.txt
  PYTHON=.venv/bin/python
fi

is_our_pid() {
  local pid=$1 owner cwd
  [ -d "/proc/$pid" ] || return 1
  owner=$(stat -c %u "/proc/$pid" 2>/dev/null || echo "")
  [ "$owner" = "$(id -u)" ] || return 1
  cwd=$(readlink "/proc/$pid/cwd" 2>/dev/null || echo "")
  [ "$cwd" = "$ROOT" ] || return 1
  tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -qF 'app.py'
}

port_pids() {
  ss -ltnpH "sport = :$PORT" 2>/dev/null \
    | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u || true
}

CANDIDATES=""
add_candidate() {
  case " $CANDIDATES " in *" $1 "*) return ;; esac
  CANDIDATES="$CANDIDATES $1"
}

if [ -f "$PID_FILE" ]; then
  pid=$(cat "$PID_FILE" 2>/dev/null || true)
  if [ -n "$pid" ] && is_our_pid "$pid"; then add_candidate "$pid"; fi
fi

for proc in /proc/[0-9]*; do
  pid=${proc#/proc/}
  [ "$pid" = "$$" ] && continue
  if is_our_pid "$pid"; then add_candidate "$pid"; fi
done

# A listener on the port that is not this project's app.py is never touched.
FOREIGN=""
for pid in $(port_pids); do
  if is_our_pid "$pid"; then
    add_candidate "$pid"
  else
    FOREIGN="$FOREIGN $pid"
  fi
done

if [ -n "${FOREIGN// /}" ]; then
  echo "error: port $PORT is already in use by pid${FOREIGN}, which is not this project's app.py" >&2
  echo "       stop it manually, or run: LABEL_PORT=<other> $0" >&2
  exit 1
fi

if [ -n "${CANDIDATES// /}" ]; then
  echo "[stop] terminating:$CANDIDATES"
  for pid in $CANDIDATES; do kill -TERM "$pid" 2>/dev/null || true; done
  for _ in $(seq 1 50); do
    alive=""
    for pid in $CANDIDATES; do
      kill -0 "$pid" 2>/dev/null && alive="$alive $pid"
    done
    [ -z "$alive" ] && break
    sleep 0.2
  done
  for pid in $CANDIDATES; do
    if kill -0 "$pid" 2>/dev/null; then
      echo "[stop] force killing: $pid"
      kill -KILL "$pid" 2>/dev/null || true
    fi
  done
  rm -f "$PID_FILE"
  sleep 0.2
else
  echo "[stop] no running instance found"
fi

for pid in $(port_pids); do
  if [ -d "/proc/$pid" ]; then
    echo "error: port $PORT is held by pid $pid, which is not this project's app.py" >&2
    echo "       stop it manually, or run: LABEL_PORT=<other> $0" >&2
    exit 1
  fi
done

mkdir -p "$(dirname -- "$LOG_FILE")" "$(dirname -- "$PID_FILE")"

if [ "$FOREGROUND" = "1" ]; then
  echo "[start] http://$HOST:$PORT (foreground)"
  exec "$PYTHON" app.py --host "$HOST" --port "$PORT"
fi

echo "[start] launching on $HOST:$PORT"
nohup "$PYTHON" app.py --host "$HOST" --port "$PORT" >>"$LOG_FILE" 2>&1 &
pid=$!
echo "$pid" > "$PID_FILE"
disown "$pid" 2>/dev/null || true

probe_host=$HOST
case "$HOST" in 0.0.0.0|::|"") probe_host=127.0.0.1 ;; esac

ready=0
for _ in $(seq 1 75); do
  kill -0 "$pid" 2>/dev/null || break
  if curl -fsS -o /dev/null --max-time 1 "http://$probe_host:$PORT/" 2>/dev/null; then ready=1; break; fi
  sleep 0.2
done

if [ "$ready" = "1" ]; then
  echo "[ok] running (pid $pid) -> http://$probe_host:$PORT"
  echo "     log: $LOG_FILE"
else
  echo "[fail] server did not become ready; last log lines:" >&2
  tail -n 20 "$LOG_FILE" >&2 || true
  kill "$pid" 2>/dev/null || true
  rm -f "$PID_FILE"
  exit 1
fi
