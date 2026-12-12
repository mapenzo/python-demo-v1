#!/bin/sh
# Lanzador: ejecuta scripts/bootstrap.py con el primer Python 3.8+ que encuentre.
# Toda la lógica está en bootstrap.py; en Windows usa scripts/bootstrap.cmd.
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
for py in python3 python; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        exec "$py" "$DIR/bootstrap.py" "$@"
    fi
done
echo "Falta Python 3.8 o superior. Instálalo y vuelve a ejecutar scripts/bootstrap.sh." >&2
exit 1
