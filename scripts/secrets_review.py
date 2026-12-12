"""Runs gitleaks on staged changes or a path."""

import argparse
import subprocess
import sys
from pathlib import Path

from _tools import ROOT, tool, read_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", default=".")
    parser.add_argument("--out-dir", default=".security")
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--fail-on", action="store_true")
    args = parser.parse_args()

    gitleaks = tool("gitleaks")
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "gitleaks.json"
    if json_path.exists():
        json_path.unlink()

    cmd = [
        gitleaks,
        "--no-banner",
        "--redact",
        "--report-format", "json",
        "--report-path", str(json_path),
        "--exit-code", "1",
    ]
    if args.staged:
        cmd = [gitleaks, "git", "--staged", *cmd[1:]]
    else:
        cmd = [gitleaks, "dir", args.path, *cmd[1:]]

    proc = subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    # gitleaks uses 1 for "leaks found"; anything higher is a real error.
    if proc.returncode > 1:
        if proc.stdout:
            print(proc.stdout, end="")
        if proc.stderr:
            print(proc.stderr, end="")
        print(f"gitleaks termino con codigo {proc.returncode}")
        return 2

    findings = []
    if json_path.is_file():
        try:
            findings = read_json(json_path) or []
        except (OSError, ValueError) as exc:
            print(f"No se pudo leer {json_path}: {exc}")
            return 2
    if proc.returncode == 1 and not findings:
        print("gitleaks reporto un secreto pero no genero hallazgos legibles.")
        return 2
    rules = sorted({f.get("RuleID", "") for f in findings})
    print(f"gitleaks - {len(findings)} secreto(s) potencial(es): {', '.join(rules) or '0'}")

    for finding in findings[:20]:
        print(
            f"  {finding.get('RuleID', '')} {finding.get('File', '')}:"
            f"{finding.get('StartLine', 0)}  {finding.get('Description', '')}"
        )
    if len(findings) > 20:
        print(f"  ... y {len(findings) - 20} mas")
    print(f"JSON: {json_path}")

    if args.fail_on and findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
