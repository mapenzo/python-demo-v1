"""Runs the project's verification commands from checks.json, without a shell.

Cada check (test, lint, typecheck) es:
  - una lista de argumentos, un solo comando:  ["uv", "run", "pytest", "-q"]
  - una lista de listas, varios comandos en orden (se detiene en el primero que falla):
        [["ruff", "check", "."], ["ruff", "format", "--check", "."]]
  - vacío ("" o []): no configurado.
"python" se resuelve al Python que ejecuta este script.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from _tools import ROOT, child_env, reexec_with_toolchain

NAMES = ("test", "lint", "typecheck")
HINT = 'usa una lista de argumentos, p. ej. ["uv", "run", "pytest"]; varias listas ejecutan varios comandos en orden'


def commands(name, value):
    """Lista de comandos (cada uno una lista de str) de un check, o None si no está configurado."""
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, str):
        raise ValueError(f'"{name}" es una cadena: {HINT}')
    if not isinstance(value, list):
        raise ValueError(f'"{name}" debe ser una lista: {HINT}')
    if all(isinstance(item, str) for item in value):
        value = [value]
    for command in value:
        if (not isinstance(command, list) or not command or not command[0]
                or not all(isinstance(arg, str) for arg in command)):
            raise ValueError(f'"{name}" tiene un comando que no es una lista de cadenas: {HINT}')
    return value


def resolve(argv, env):
    """argv con el ejecutable resuelto, o None si no existe."""
    exe = argv[0]
    if exe in ("python", "python3"):
        return [sys.executable] + argv[1:]
    found = shutil.which(exe, path=env["PATH"])
    return [found] + argv[1:] if found else None


def show(text):
    if text:
        print(text, end="" if text.endswith("\n") else "\n")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="checks.json")
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    if not config_path.is_file():
        print(f"Falta {args.config}. Define test, lint y typecheck antes de verificar.")
        return 2

    try:
        checks = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"No se pudo leer {config_path}: {exc}")
        return 2
    if not isinstance(checks, dict):
        print(f"{config_path} debe ser un objeto JSON con test, lint y typecheck.")
        return 2

    try:
        plan = {name: commands(name, checks.get(name)) for name in NAMES}
    except ValueError as exc:
        print(f"{config_path.name}: {exc}")
        return 2

    reexec_with_toolchain()
    env = child_env()

    ran = 0
    failed = []
    for name in NAMES:
        steps = plan[name]
        if steps is None:
            print(f"[check] {name}: no configurado")
            continue
        ran += 1
        ok = True
        for argv in steps:
            print(f"[check] {name}: {subprocess.list2cmdline(argv)}")
            full = resolve(argv, env)
            if full is None:
                print(f"[check] {name}: no se encontró el ejecutable {argv[0]!r}")
                ok = False
                break
            proc = subprocess.run(
                full, cwd=ROOT, env=env, capture_output=True, text=True, errors="replace",
            )
            show(proc.stdout)
            show(proc.stderr)
            if proc.returncode != 0:
                print(f"[check] {name}: FALLO (codigo {proc.returncode})")
                ok = False
                break
        if ok:
            print(f"[check] {name}: OK")
        else:
            failed.append(name)

    if ran == 0:
        print(f"Nada configurado en {args.config}. Define al menos test, lint o typecheck.")
        return 2
    if failed:
        print(f"[check] Fallaron: {', '.join(failed)}")
        return 1
    print("[check] OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
