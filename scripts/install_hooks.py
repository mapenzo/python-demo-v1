"""Activa el hook de pre-commit de este repo (core.hooksPath=scripts/hooks).

Lo ejecuta bootstrap.py; también se puede lanzar a mano: python scripts/install_hooks.py
"""

import os
import subprocess
import sys

from _tools import ROOT


def install(quiet=False):
    """Devuelve 0 si activó el hook, 1 si falla, 3 si ROOT no es un repo git."""
    hook = ROOT / "scripts" / "hooks" / "pre-commit"
    if not hook.is_file():
        print(f"Falta {hook}")
        return 1
    try:
        top = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, errors="replace",
        )
    except OSError:
        top = None
    if top is None or top.returncode != 0:
        if not quiet:
            print("No hay repo git. Ejecuta 'git init' y vuelve a lanzar scripts/install_hooks.py.")
        return 3
    if os.name != "nt":
        hook.chmod(0o755)
    proc = subprocess.run(["git", "-C", str(ROOT), "config", "core.hooksPath", "scripts/hooks"])
    if proc.returncode != 0:
        print("No se pudo configurar core.hooksPath")
        return 1
    print("Hook activado: core.hooksPath=scripts/hooks")
    print("Bypass: SKIP_SECURITY=1 o git commit --no-verify")
    return 0


if __name__ == "__main__":
    code = install()
    sys.exit(1 if code == 3 else code)
