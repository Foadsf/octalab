#!/usr/bin/env sh
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${OCTALAB_PYTHON:-}" ]; then
    PY="$OCTALAB_PYTHON"
elif [ -x "$DIR/.venv/bin/python" ]; then
    PY="$DIR/.venv/bin/python"
else
    PY="python3"
fi
exec "$PY" "$DIR/launch_octalab.py" "$@"
