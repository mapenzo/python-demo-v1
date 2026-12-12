#!/bin/sh
# Lanzador: run.sh <script.py> [args...]. Ejecuta un script de scripts/ (o una ruta)
# con el primer Python 3.8+ que encuentre.
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
if [ $# -lt 1 ]; then
    echo "uso: run.sh <script.py> [args...]" >&2
    exit 2
fi
script=$1
shift
if [ -f "$DIR/$script" ]; then
    script=$DIR/$script
fi
for py in python3 python; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        exec "$py" "$script" "$@"
    fi
done
echo "Falta Python 3.8 o superior. Instálalo y vuelve a ejecutar." >&2
exit 1
