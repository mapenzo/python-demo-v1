"""Security gate for staged changes. Lo lanza el hook scripts/hooks/pre-commit.

Bypass: SKIP_SECURITY=1 o git commit --no-verify.
"""

import os
import re
import subprocess
import sys

from _tools import BOOTSTRAP_HINT, ROOT, child_env

SCRIPTS = ROOT / "scripts"
IGNORED = re.compile(r"(^|/)(\.tools|\.git|\.security|fixtures|node_modules|dist|build|out|coverage|vendor)/")
LOCKFILES = re.compile(
    r"(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|requirements\.txt|poetry\.lock|Pipfile\.lock|"
    r"go\.mod|go\.sum|Cargo\.lock|Cargo\.toml|pom\.xml|gradle\.lockfile|build\.gradle|build\.gradle\.kts|"
    r"composer\.lock|composer\.json|Gemfile\.lock|Gemfile|packages\.lock\.json|uv\.lock|pyproject\.toml|"
    r"mix\.lock|pubspec\.lock|Podfile\.lock)$"
)


# Los marcadores que deja `sync_template.py` cuando un archivo editado choca con el template.
CONFLICT_START = re.compile(rb"^<{7} local\r?$", re.MULTILINE)
CONFLICT_END = re.compile(rb"^>{7} template\r?$", re.MULTILINE)


def say(message):
    print(message, flush=True)


def step(script, *args):
    """Ejecuta un script del template con el Python del hook; devuelve su código de salida."""
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=ROOT, env=child_env()).returncode


def staged_files():
    proc = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    names = [name for name in proc.stdout.split("\0") if name]
    return [name for name in names if not IGNORED.search(name)]


def files_with_conflict_markers(names):
    """Archivos del índice con los marcadores de conflicto de sync (se lee el índice, no el árbol de trabajo)."""
    found = []
    for name in names:
        proc = subprocess.run(["git", "show", f":{name}"], cwd=ROOT, capture_output=True)
        if proc.returncode == 0 and CONFLICT_START.search(proc.stdout) and CONFLICT_END.search(proc.stdout):
            found.append(name)
    return found


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if os.environ.get("SKIP_SECURITY") == "1":
        say("pre-commit: security checks skipped (SKIP_SECURITY=1)")
        return 0

    marked = files_with_conflict_markers(staged_files())
    if marked:
        say("pre-commit: marcadores de conflicto sin resolver (<<<<<<< local ... >>>>>>> template) en:")
        for name in marked:
            say(f"  {name}")
        say("Resuélvelos y vuelve a hacer git add, o usa --no-verify.")
        return 1

    say("pre-commit: gitleaks on staged files")
    status = step("secrets_review.py", "--staged", "--fail-on")
    if status != 0:
        say("pre-commit: blocked by gitleaks (possible secret). Remove it or use --no-verify.")
        return status

    say("pre-commit: Semgrep on staged files")
    status = step("security_review.py", "--staged", "--fail-on", "ERROR")
    if status == 2:
        say(f"pre-commit: Semgrep no pudo escanear (código 2). Si faltan las reglas, {BOOTSTRAP_HINT}.")
        return status
    if status != 0:
        say("pre-commit: blocked by Semgrep (ERROR findings). Fix them or use --no-verify.")
        return status

    if any(LOCKFILES.search(name) for name in staged_files()):
        say("pre-commit: Trivy on dependencies")
        status = step("cve_review.py", "--staged", "--fail-on")
        if status != 0:
            say("pre-commit: blocked by Trivy (HIGH/CRITICAL CVEs). Fix them or use --no-verify.")
            return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
