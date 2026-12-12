"""Runs Semgrep on staged content, changed files, or an explicit path."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _tools import BOOTSTRAP_HINT, ROOT, tool, read_json

LEVEL = {"ERROR": 0, "WARNING": 1, "INFO": 2}
SKIP = re.compile(
    r"(^|/)(\.tools|\.git|\.security|fixtures|node_modules|dist|build|out|coverage|vendor|\.venv|venv|\.tox|target)/"
)
# Rule directories used by default, inside the pinned semgrep-rules checkout.
RULE_DIRS = ("python", "javascript", "typescript", "bash", "dockerfile", "generic", "yaml/github-actions")


def rules_dir():
    """Pinned rules from scripts/bootstrap.py; SEMGREP_RULES_DIR overrides the location."""
    return Path(os.environ.get("SEMGREP_RULES_DIR") or ROOT / ".tools" / "rules" / "semgrep")


def local_rules_ok():
    base = rules_dir()
    return all((base / name).is_dir() for name in RULE_DIRS)


def git_raw(*args):
    proc = subprocess.run(
        ["git", "-C", str(ROOT), "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def git(*args):
    code, out, err = git_raw(*args)
    if code != 0:
        raise RuntimeError(err.strip() or f"git {' '.join(args)} fallo")
    return out


def changed_files(staged, base):
    if staged:
        out = git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
        baseline = ""
    else:
        baseline = base
        if not baseline:
            code, _, _ = git_raw("rev-parse", "--verify", "HEAD")
            baseline = "HEAD" if code == 0 else ""
        if baseline:
            out = git("diff", "--name-only", "--diff-filter=ACMR", baseline, "--")
        else:
            out = git("ls-files", "--cached", "--others", "--exclude-standard")
        out += git("ls-files", "--others", "--exclude-standard")
    names = []
    for line in out.splitlines():
        name = line.strip()
        if not name or SKIP.search(name) or name in names:
            continue
        if (ROOT / name).exists():
            names.append(name)
    return names, baseline


def materialize_index(names):
    """Write the staged version of each path to a temp dir."""
    tmp = Path(tempfile.mkdtemp(prefix="semgrep-index-"))
    try:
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
    parser.add_argument("--base", default="")
    parser.add_argument("--path", default=None)
    parser.add_argument("--config", default=None,
                        help="reglas de Semgrep (p. ej. p/default, que usa la red); por defecto, las reglas locales de .tools/rules")
    parser.add_argument("--offline", action="store_true",
                        help="exige las reglas locales y no acepta --config")
    parser.add_argument("--severity", default="WARNING")
    parser.add_argument("--out-dir", default=".security")
    parser.add_argument("--fail-on", default="", choices=["", "ERROR", "WARNING", "INFO"])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--staged", action="store_true")
    args = parser.parse_args()

    if args.offline and args.config:
        print("--offline no se combina con --config: usa las reglas locales.")
        return 2
    local = not args.config
    if local and not local_rules_ok():
        print(f"faltan reglas; {BOOTSTRAP_HINT}")
        return 2

    semgrep = tool("semgrep")
    code, inside, _ = git_raw("rev-parse", "--is-inside-work-tree")
    in_git = code == 0 and inside.strip() == "true"

    temp_dir = None
    try:
        if args.path is not None or args.all or not in_git:
            targets = [args.path or "."]
            direct = True
            baseline = ""
        else:
            try:
                names, baseline = changed_files(args.staged, args.base)
            except RuntimeError as exc:
                print(f"No se pudieron leer los archivos a escanear: {exc}")
                return 2
            if not names:
                if args.staged:
                    print("Sin archivos staged. Nada que escanear.")
                else:
                    print(f"Sin cambios respecto a '{baseline}'. Nada que escanear.")
                return 0
            if args.staged:
                temp_dir = materialize_index(names)
                targets = [str(temp_dir / name) for name in names]
                direct = True
                baseline = ""
                if len(" ".join(targets)) > 30000:
                    targets = [str(temp_dir)]
            else:
                targets = names
                direct = False

        out_dir = Path(args.out_dir)
        if not out_dir.is_absolute():
            out_dir = ROOT / out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "semgrep.json"

        # Semgrep prefixes rule ids with the config path relative to its cwd. Running
        # from the rules dir keeps ids like python.lang... so `nosemgrep:` comments
        # written for p/default keep working. --baseline-commit needs cwd in the repo,
        # so that rare branch keeps cwd=ROOT and gets prefixed ids.
        use_baseline = bool(baseline) and not direct and len(" ".join(targets)) > 30000
        run_cwd = ROOT
        cmd = [semgrep]
        if not local:
            cmd += ["--config", args.config]
        elif use_baseline:
            for name in RULE_DIRS:
                cmd += ["--config", str(rules_dir() / name)]
        else:
            run_cwd = rules_dir()
            for name in RULE_DIRS:
                cmd += ["--config", name]
            targets = [str(ROOT / t) for t in targets]
            if all(Path(t).resolve().is_relative_to(ROOT) for t in targets):
                cmd += ["--project-root", str(ROOT)]
            # Otherwise omit it: Semgrep silently skips targets outside the project root.
        cmd += [
            "--metrics=off",
            "--quiet",
            "--json",
            "--output", str(json_path),
        ]
        if args.severity == "ERROR":
            cmd += ["--severity", "ERROR"]
        elif args.severity == "WARNING":
            cmd += ["--severity", "ERROR", "--severity", "WARNING"]
        if use_baseline:
            cmd += ["--baseline-commit", baseline, args.path or "."]
        elif not baseline and not direct and len(" ".join(targets)) > 30000:
            cmd += [str(ROOT / (args.path or "."))]
        else:
            cmd += targets

        env = os.environ.copy()
        env["SEMGREP_ENABLE_VERSION_CHECK"] = "0"  # no network call to look for updates
        env["SEMGREP_SEND_METRICS"] = "off"
        env["PYTHONUTF8"] = "1"  # on Windows, Semgrep would read the rule files as cp1252
        # List argv, no shell; the arguments are the user's own CLI paths.
        proc = subprocess.run(
            cmd, cwd=run_cwd, env=env, capture_output=True, text=True, errors="replace"
        )
        if proc.returncode != 0:
            if proc.stdout:
                print(proc.stdout, end="")
            if proc.stderr:
                print(proc.stderr, end="")
            print("CMD: " + " ".join(cmd))
            print(f"Semgrep termino con codigo {proc.returncode}")
            return 2
        if not json_path.is_file():
            print(f"Semgrep no genero {json_path}")
            return 2

        try:
            data = read_json(json_path)
        except (OSError, ValueError) as exc:
            print(f"No se pudo leer {json_path}: {exc}")
            return 2
        if data is None:
            print(f"{json_path} esta vacio.")
            return 2
        results = data.get("results") or []
        errors = sum(1 for r in results if r.get("extra", {}).get("severity") == "ERROR")
        warnings = sum(1 for r in results if r.get("extra", {}).get("severity") == "WARNING")
        print(f"Semgrep {data.get('version', '')} - {len(results)} hallazgo(s): {errors} ERROR, {warnings} WARNING")

        ordered = sorted(results, key=lambda r: LEVEL.get(r.get("extra", {}).get("severity"), 9))
        for result in ordered[:20]:
            path = result.get("path", "")
            p = Path(path)
            if not p.is_absolute():
                p = ROOT / p
            try:
                resolved = p.resolve()
                base = temp_dir.resolve() if temp_dir and resolved.is_relative_to(temp_dir.resolve()) else ROOT
                path = str(resolved.relative_to(base))
            except ValueError:
                pass
            line = result.get("start", {}).get("line", 0)
            severity = result.get("extra", {}).get("severity", "")
            print(f"  {severity:<7} {path}:{line}  {result.get('check_id', '')}")
        if len(results) > 20:
            print(f"  ... y {len(results) - 20} mas")
        print(f"JSON: {json_path}")

        if args.fail_on:
            threshold = LEVEL.get(args.fail_on, 0)
            if any(LEVEL.get(r.get("extra", {}).get("severity"), 9) <= threshold for r in results):
                return 1
        return 0
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
