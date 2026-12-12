#!/bin/sh
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[ -f "$ROOT/.tools/env.sh" ] && . "$ROOT/.tools/env.sh"
PY=${PYTHON:-python}
if ! command -v "$PY" >/dev/null 2>&1 && [ ! -x "$PY" ]; then
    echo "check: python no encontrado. Ejecuta scripts/bootstrap.sh." >&2
    exit 2
fi
exec "$PY" "$ROOT/scripts/check.py" "$@"
