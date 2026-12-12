"""Instala el toolchain fijado en .tools/. Funciona igual en Windows y en Linux.

Uso: python scripts/bootstrap.py [--force]
Los lanzadores scripts/bootstrap.cmd, bootstrap.ps1 y bootstrap.sh buscan un Python
(o lo instalan con uv) y ejecutan este archivo. Vuelve a ejecutarlo tras mover el repo.
Solo usa la biblioteca estándar (Python 3.8 o superior).
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

import install_hooks
from _python import pick_python

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".tools"
BIN = TOOLS / "bin"
PINS = json.loads((Path(__file__).resolve().parent / "pins.json").read_text(encoding="utf-8"))

# Reglas de semgrep/semgrep-rules (Semgrep Rules License v1.0: uso interno y en
# CI; no se redistribuyen ni se ofrecen como servicio). Se descargan aquí, en
# .tools/rules/, y nunca se commitean.
RULE_DIRS = ("python", "javascript", "typescript", "bash", "dockerfile", "generic", "yaml/github-actions")
# Fuera del paquete default del registro aunque no sean de auditoría.
RULE_EXCLUDE = {
    "python/lang/security/audit/dangerous-subprocess-use-tainted-env-args.yaml",
    "generic/ci/audit/changed-semgrepignore.yaml",
}
AUDIT = re.compile(r"^\s*subcategory:\s*\n\s*- ['\"]?audit['\"]?\s*$", re.M)
RULE_ID = re.compile(r"^(\s*- id: )['\"]?([^'\"\r\n]+)['\"]?[ \t]*$", re.M)


def die(message):
    print(message, file=sys.stderr)
    raise SystemExit(1)


def detect_platform():
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        arch = "x64"
    elif machine in ("aarch64", "arm64"):
        arch = "arm64"
    else:
        die(f"Arquitectura no soportada: {machine}")
    if sys.platform.startswith("win"):
        if arch != "x64":
            die(f"Windows {arch} no soportado; solo x64.")
        return "windows", arch, ".exe"
    if sys.platform.startswith("linux"):
        return "linux", arch, ""
    die(f"SO no soportado: {sys.platform}")


OS, ARCH, EXT = detect_platform()
PLATFORM = f"{OS}-{ARCH}"


def cache_dir():
    explicit = os.environ.get("SDC_CACHE")
    if explicit:
        return Path(explicit)
    base = os.environ.get("XDG_CACHE_HOME")
    if base:
        return Path(base) / "opencode-sdc"
    try:
        return Path.home() / ".cache" / "opencode-sdc"
    except RuntimeError:
        die("No se encontró el directorio personal ni SDC_CACHE. Fija SDC_CACHE en una ruta con permiso de escritura.")


def file_sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url, dest, sha, cache):
    """Copia a dest un archivo verificado con SHA256, usando la caché compartida.

    La clave de la caché incluye el SHA256: un pin nuevo nunca reutiliza un archivo viejo.
    """
    dest = Path(dest)
    asset = dest.name
    cached = cache / "downloads" / f"{sha}-{asset}"
    if cached.is_file():
        if file_sha(cached) == sha:
            print(f"cache: {asset}")
            shutil.copyfile(cached, dest)
            return
        print(f"cache corrupta: {asset}")
        cached.unlink()
    print(f"Descargando {asset}...")
    # Nombre temporal en la misma carpeta y replace al final: una descarga cortada o
    # dos bootstraps a la vez no dejan un archivo a medias con el nombre final.
    part = cached.with_name(f"{cached.name}.{os.getpid()}.part")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "opencode-sdc-bootstrap"})
        with urllib.request.urlopen(request, timeout=120) as response, open(part, "wb") as out:  # nosemgrep
            shutil.copyfileobj(response, out)
    except OSError as exc:
        part.unlink(missing_ok=True)
        die(f"Falló la descarga de {asset}: {exc}")
    actual = file_sha(part)
    if actual != sha:
        part.unlink()
        die(f"SHA256 no coincide para {asset}\n  esperado: {sha}\n  obtenido: {actual}")
    os.replace(part, cached)
    shutil.copyfile(cached, dest)


def extract(archive, dest):
    archive = str(archive)
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(dest)
    else:
        with tarfile.open(archive) as bundle:
            for member in bundle.getmembers():
                target = (Path(dest) / member.name).resolve()
                if Path(dest).resolve() not in target.parents and target != Path(dest).resolve():
                    die(f"Ruta insegura en {archive}: {member.name}")
                if member.isfile() or member.isdir():
                    bundle.extract(member, dest)


def run_output(cmd, env=None, cwd=None):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", env=env, cwd=cwd)
    except OSError:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def tool_version(name, exe):
    if name == "uv":
        out = run_output([str(exe), "--version"])
        return out.split()[1] if len(out.split()) > 1 else ""
    if name == "trivy":
        match = re.search(r"^Version: (.+)$", run_output([str(exe), "--version"]), re.M)
    else:  # gitleaks
        out = run_output([str(exe), "version"])
        return out.splitlines()[0] if out else ""
    return match.group(1) if match else ""


def install_tool(name, force, cache):
    pin = PINS[name]
    asset = pin["assets"][PLATFORM]
    exe = name + EXT
    target = BIN / exe
    if not force and target.is_file() and tool_version(name, target) == pin["version"]:
        return
    tmp = TOOLS / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "extract").mkdir(parents=True)
    archive = tmp / asset["url"].rsplit("/", 1)[1]
    download(asset["url"], archive, asset["sha256"], cache)
    extract(archive, tmp / "extract")
    found = next((p for p in (tmp / "extract").rglob(exe) if p.is_file()), None)
    if found is None:
        die(f"No se encontró {exe} dentro de {archive.name}")
    shutil.copyfile(found, target)
    target.chmod(0o755)
    shutil.rmtree(tmp, ignore_errors=True)


def rules_ready(rules):
    rules_pin = PINS["semgrep_rules"]
    try:
        commit = (rules / ".commit").read_text(encoding="utf-8").strip()
        layout = (rules / ".layout").read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return commit == rules_pin["commit"] and layout == str(rules_pin["layout"])


def install_rules(force, cache):
    rules = TOOLS / "rules" / "semgrep"
    if not force and rules_ready(rules):
        return
    pin = PINS["semgrep_rules"]
    tmp = TOOLS / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    archive = tmp / "semgrep-rules.tar.gz"
    download(f"https://github.com/semgrep/semgrep-rules/archive/{pin['commit']}.tar.gz", archive, pin["sha256"], cache)
    shutil.rmtree(rules, ignore_errors=True)
    rules.mkdir(parents=True)
    prefix = f"semgrep-rules-{pin['commit']}/"
    # Solo los YAML: los ejemplos de prueba (p. ej. un reverse shell) los borra el antivirus.
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            rel = member.name[len(prefix):]
            if not rel.endswith((".yaml", ".yml")) or rel.endswith((".test.yaml", ".test.yml")):
                continue
            if not any(rel == d or rel.startswith(d + "/") for d in RULE_DIRS):
                continue
            if ".." in rel.split("/"):
                die(f"Ruta insegura en las reglas: {member.name}")
            out = rules / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            data = bundle.extractfile(member).read()
            out.write_bytes(data)
    # El registro (p/default) usa ids <carpeta>.<archivo>.<id> y deja fuera las reglas de
    # auditoría. Se imita aquí para que los `nosemgrep:` existentes sigan valiendo y el
    # hook no bloquee código corriente.
    for path in sorted(rules.rglob("*.y*ml")):
        text = path.read_bytes().decode("utf-8")
        if path.relative_to(rules).as_posix() in RULE_EXCLUDE or AUDIT.search(text):
            path.unlink()
            continue
        text = RULE_ID.sub(lambda m: f"{m.group(1)}{path.stem}.{m.group(2)}", text)
        path.write_bytes(text.encode("utf-8"))
    (rules / ".commit").write_text(pin["commit"] + "\n", encoding="utf-8", newline="\n")
    (rules / ".layout").write_text(str(pin["layout"]) + "\n", encoding="utf-8", newline="\n")
    shutil.rmtree(tmp, ignore_errors=True)


def posix(path):
    """Ruta con barras y, en Windows, en forma de Git Bash (C:\\a -> /c/a) para .tools/env.sh."""
    text = str(path).replace("\\", "/")
    match = re.match(r"^([A-Za-z]):/(.*)$", text)
    return f"/{match.group(1).lower()}/{match.group(2)}" if match else text


def main():
    force = any(arg in ("--force", "-Force", "-force") for arg in sys.argv[1:])
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    cache = cache_dir()
    for folder in (BIN, TOOLS / "python", TOOLS / "uv-tools"):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        (cache / "downloads").mkdir(parents=True, exist_ok=True)
        (cache / "uv").mkdir(parents=True, exist_ok=True)
    except OSError:
        die(f"No se pudo crear la caché compartida en {cache}. Fija SDC_CACHE en una ruta con permiso de escritura.")

    # Todo lo que ejecuta uv (y pick_python) hereda estas variables.
    os.environ["UV_PYTHON_INSTALL_DIR"] = str(TOOLS / "python")
    os.environ["UV_TOOL_DIR"] = str(TOOLS / "uv-tools")
    os.environ["UV_TOOL_BIN_DIR"] = str(BIN)
    os.environ["UV_CACHE_DIR"] = str(cache / "uv")

    for name in ("uv", "trivy", "gitleaks"):
        install_tool(name, force, cache)

    uv = BIN / ("uv" + EXT)
    version = PINS["python"]
    py = pick_python(uv, version)
    if not py:
        print(f"Instalando Python {version}...")
        subprocess.run([str(uv), "python", "install", "--no-registry", "--no-bin", version], check=True)
        py = pick_python(uv, version)
        if not py:
            die(f"No se encontró Python {version} tras instalarlo.")
    print(f"Python: {py}")

    semgrep = BIN / ("semgrep" + EXT)
    semgrep_version = PINS["semgrep"]
    if force or run_output([str(semgrep), "--version"]) != semgrep_version:
        print(f"Instalando Semgrep {semgrep_version}...")
        subprocess.run([str(uv), "tool", "install", "--force", f"semgrep=={semgrep_version}", "--python", py], check=True)

    install_rules(force, cache)

    py_posix = posix(py)
    bin_posix = posix(BIN)
    (TOOLS / "python-path").write_text(str(py) + "\n", encoding="utf-8", newline="\n")
    lines = ["# Generated by scripts/bootstrap.py. Re-run it after moving the repo."]
    # El directorio de un Python del sistema no va en el PATH: pasaría por delante de él.
    if (TOOLS.resolve() in Path(py).resolve().parents):
        lines.append(f'export PATH="{bin_posix}:{posix(Path(py).parent)}:$PATH"')
    else:
        lines.append(f'export PATH="{bin_posix}:$PATH"')
    lines.append(f'export PYTHON="{py_posix}"')
    (TOOLS / "env.sh").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    summary = [
        ("uv", tool_version("uv", uv), PINS["uv"]["version"]),
        ("trivy", tool_version("trivy", BIN / ("trivy" + EXT)), PINS["trivy"]["version"]),
        ("gitleaks", tool_version("gitleaks", BIN / ("gitleaks" + EXT)), PINS["gitleaks"]["version"]),
        ("Semgrep", run_output([str(semgrep), "--version"]), semgrep_version),
    ]
    print(f"uv {summary[0][1]}")
    print(f"Python {run_output([py, '--version']).split()[-1]}")
    for label, actual, _ in summary[3:] + summary[1:3]:
        print(f"{label} {actual}")
    print(f"Reglas de Semgrep {PINS['semgrep_rules']['commit'][:7]}")

    for label, actual, expected in summary:
        if actual != expected:
            die(f"{label} no quedó en {expected}")
    if not rules_ready(TOOLS / "rules" / "semgrep"):
        die(f"Las reglas de Semgrep no quedaron en {PINS['semgrep_rules']['commit']}")
    if (ROOT / ".git").exists():
        install_hooks.install(quiet=True)
    print("Bootstrap OK")


if __name__ == "__main__":
    main()
