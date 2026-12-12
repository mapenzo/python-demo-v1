"""Elige el Python que usa el proyecto. Lo importa bootstrap.py.

pick_python(uv, version) devuelve la ruta de un Python o None. Orden:
  1. el Python gestionado de este proyecto (dentro de UV_PYTHON_INSTALL_DIR=.tools/python);
  2. un Python del sistema con la misma versión menor (3.12.x para 3.12.16);
  3. nada: el llamador instala `version` en .tools/python.
Se descarta un Python que uv gestiona fuera de .tools/ (otro proyecto, o registrado
por uv en Windows): desaparece cuando se borra ese proyecto y rompe el .venv de este.
"""

import os
import re
import subprocess
import tempfile

# Un Python que uv instaló: .../cpython-3.12.16-windows-x86_64-none/...
_UV_MANAGED = re.compile(r"cpython-\d[^/\\]*-")


def _norm(path):
    return os.path.normcase(os.path.abspath(str(path)))


def _find(uv, spec, preference, cwd):
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["UV_PYTHON_PREFERENCE"] = preference
    # cwd sin .venv: uv devolvería el .venv del proyecto como si fuera un Python del sistema.
    proc = subprocess.run(
        [str(uv), "python", "find", "--no-project", spec],
        cwd=cwd, env=env, capture_output=True, text=True, errors="replace",
    )
    out = proc.stdout.strip().splitlines()
    if proc.returncode != 0 or not out:
        return None
    return out[-1].strip()


def pick_python(uv, version):
    minor = version.rsplit(".", 1)[0]
    install_dir = os.environ.get("UV_PYTHON_INSTALL_DIR")
    with tempfile.TemporaryDirectory() as empty:
        found = _find(uv, version, "only-managed", empty)
        if found and install_dir:
            root = _norm(install_dir)
            if _norm(found).startswith(root + os.sep):
                return found
        found = _find(uv, minor, "only-system", empty)
        if found and not _UV_MANAGED.search(found):
            return found
    return None
