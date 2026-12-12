"""Shared paths and environment for the template scripts."""

import json
import locale
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / ".tools" / "bin"
BOOTSTRAP_HINT = "ejecuta el bootstrap (scripts\\bootstrap.cmd o scripts/bootstrap.sh)"


def tool(name):
    """Absolute path to a tool, or exit 2 with the bootstrap hint."""
    candidates = [BIN / (name + ".exe"), BIN / name] if os.name == "nt" else [BIN / name, BIN / (name + ".exe")]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    sys.stderr.write(f"{name} no encontrado; {BOOTSTRAP_HINT}.\n")
    raise SystemExit(2)


def child_env():
    """Environment with .tools/bin and the Python directory first on PATH."""
    env = os.environ.copy()
    parts = [str(BIN)]
    # Solo el directorio de un Python de .tools/: el de un Python del sistema (/usr/bin)
    # pasaría por delante del resto del PATH.
    if (ROOT / ".tools").resolve() in Path(sys.executable).resolve().parents:
        parts.append(str(Path(sys.executable).parent))
    parts.append(env.get("PATH", ""))
    env["PATH"] = os.pathsep.join(p for p in parts if p)
    env["PYTHON"] = Path(sys.executable).as_posix()
    # uv run must use the toolchain Python, not download another one.
    env["UV_PYTHON"] = sys.executable
    return env


def read_json(path):
    """Read tool JSON; Windows tools may write the OS locale instead of UTF-8."""
    raw = Path(path).read_bytes()
    if not raw.strip():
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return json.loads(raw.decode(locale.getpreferredencoding(False)))


def toolchain_python():
    """Ruta del Python que dejó bootstrap en .tools/python-path, o None."""
    try:
        text = (ROOT / ".tools" / "python-path").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    match = re.match(r"^/([A-Za-z])/(.*)$", text)  # forma de Git Bash que escribía el bootstrap viejo
    if os.name == "nt" and match:
        text = f"{match.group(1)}:/{match.group(2)}"
    path = Path(text)
    return path if path.is_file() else None


def reexec_with_toolchain():
    """Si este script corre con otro Python, lo repite con el del toolchain y sale con su código."""
    target = toolchain_python()
    if target is None or os.environ.get("SDC_REEXEC"):
        return
    try:
        if os.path.samefile(target, sys.executable):
            return
    except OSError:
        return
    env = os.environ.copy()
    env["SDC_REEXEC"] = "1"
    raise SystemExit(subprocess.run([str(target), *sys.argv], env=env).returncode)
