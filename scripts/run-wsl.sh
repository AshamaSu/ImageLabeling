#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

CONFIG_FILE=${LABEL_CONFIG_FILE:-$HOME/.imagelabeling/model.env}
if [ -f "$CONFIG_FILE" ]; then
  # Optional local configuration file. Keep secrets outside the repository.
  set -a
  . "$CONFIG_FILE"
  set +a
fi

HOST=${LABEL_HOST:-127.0.0.1}
PORT=${LABEL_PORT:-8788}
: "${LABEL_MODEL_REMOTE_ENABLED:=false}"
export LABEL_MODEL_REMOTE_ENABLED

if python3 -c 'import PIL' >/dev/null 2>&1; then
  exec python3 app.py --host "$HOST" --port "$PORT"
fi

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python app.py --host "$HOST" --port "$PORT"
