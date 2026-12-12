"""Runs Trivy over the project (or the staged index) to report dependency CVEs."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _tools import ROOT, tool, read_json

ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}
SKIP_DIRS = ".tools,.git,.security,fixtures,node_modules,dist,build,out,coverage,vendor,.venv,venv,.tox,target"


def git(*args):
    proc = subprocess.run(
        ["git", "-C", str(ROOT), "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} fallo")
    return proc.stdout


def materialize_index():
    """Write the staged version of the repo to a temp dir."""
    names = [line.strip() for line in git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines() if line.strip()]
    tmp = Path(tempfile.mkdtemp(prefix="trivy-index-"))
    try:
        if not names:
            return tmp
        if len(" ".join(names)) > 30000:
            git("checkout-index", "-a", f"--prefix={tmp.as_posix()}/")
        else:
            git("checkout-index", f"--prefix={tmp.as_posix()}/", "--", *names)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return tmp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", default=".")
    parser.add_argument("--severity", default="HIGH,CRITICAL")
    parser.add_argument("--out-dir", default=".security")
    parser.add_argument("--fail-on", action="store_true")
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--offline", action="store_true",
                        help="no actualiza la base de Trivy; usa la que haya en caché")
    args = parser.parse_args()

    trivy = tool("trivy")
    home = Path(os.environ.get("HOME") or Path.home())  # mismo orden que bootstrap.py
    sdc_cache = Path(os.environ.get("SDC_CACHE") or Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache") / "opencode-sdc")
    cache = Path(os.environ.get("TRIVY_CACHE_DIR") or sdc_cache / "trivy")
    has_db = (cache / "db" / "trivy.db").is_file()
    if args.offline and not has_db:
        print("sin base de Trivy; ejecuta una vez sin --offline")
        return 2
    if not has_db:
        print("Primera corrida: descargando la base de vulnerabilidades de Trivy...")

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "trivy.json"

    temp_dir = None
    try:
        scan_path = args.path
        if args.staged:
            try:
                temp_dir = materialize_index()
            except RuntimeError as exc:
                print(f"No se pudo leer el indice: {exc}")
                return 2
            scan_path = str(temp_dir)

        cmd = [
            trivy,
            "fs",
            "--scanners", "vuln",
            "--severity", args.severity,
            "--format", "json",
            "--output", str(json_path),
            "--cache-dir", str(cache),
            "--skip-dirs", SKIP_DIRS,
            "--quiet",
            scan_path,
        ]
        ignore_file = ROOT / ".trivyignore"
        if ignore_file.is_file():
            cmd[2:2] = ["--ignorefile", str(ignore_file)]
        if args.offline:
            cmd[2:2] = ["--skip-db-update", "--skip-java-db-update"]
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, errors="replace")
        if proc.returncode != 0:
            if proc.stdout:
                print(proc.stdout, end="")
            if proc.stderr:
                print(proc.stderr, end="")
            print(f"Trivy termino con codigo {proc.returncode}")
            return 2
        if not json_path.is_file():
            print(f"Trivy no genero {json_path}")
            return 2

        try:
            data = read_json(json_path)
        except (OSError, ValueError) as exc:
            print(f"No se pudo leer {json_path}: {exc}")
            return 2
        if data is None:
            print(f"{json_path} esta vacio.")
            return 2
        vulns = []
        for result in data.get("Results") or []:
            vulns.extend(result.get("Vulnerabilities") or [])

        counts = {}
        for vuln in vulns:
            severity = vuln.get("Severity", "UNKNOWN")
            counts[severity] = counts.get(severity, 0) + 1
        summary = ", ".join(f"{counts[s]} {s}" for s in sorted(counts, key=lambda s: ORDER.get(s, 9))) or "0"
        print(f"Trivy - {len(vulns)} CVE(s): {summary}")

        for vuln in sorted(vulns, key=lambda v: ORDER.get(v.get("Severity"), 9))[:20]:
            fixed = vuln.get("FixedVersion") or "sin fix"
            print(
                f"  {vuln.get('Severity', ''):<8} {vuln.get('PkgName', '')} "
                f"{vuln.get('InstalledVersion', '')} -> {fixed}  {vuln.get('VulnerabilityID', '')}"
            )
        if len(vulns) > 20:
            print(f"  ... y {len(vulns) - 20} mas")
        print(f"JSON: {json_path}")

        if args.fail_on and vulns:
            return 1
        return 0
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
