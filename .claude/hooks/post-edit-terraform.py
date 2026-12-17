#!/usr/bin/env python3
"""PostToolUse hook for Edit/Write on Terraform files.

1. `terraform fmt` the edited file (silently fixes formatting).
2. `terraform validate` the directory if it is already initialised (.terraform/ exists).
3. `tflint` the directory if tflint is installed.

Problems are written to stderr with exit code 2, which feeds them back to Claude so it
fixes them in its next step. The tool call itself already happened (PostToolUse cannot block).
Missing tools are skipped, never fatal.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TF_SUFFIXES = (".tf", ".tfvars", ".tftest.hcl")


def run(cmd, cwd, timeout=90):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 0, ""  # don't punish slow machines
    except FileNotFoundError:
        return 0, ""


def main():
    data = json.loads(sys.stdin.read() or "{}")
    ti = data.get("tool_input") or {}
    path = ti.get("file_path") or ""
    if not path.endswith(TF_SUFFIXES):
        return 0
    f = Path(path)
    if not f.is_absolute():
        f = Path(data.get("cwd") or os.getcwd()) / f
    if not f.exists():
        return 0
    d = f.parent
    problems = []

    if shutil.which("terraform"):
        rc, out = run(["terraform", "fmt", "-no-color", str(f)], d)
        if rc != 0:
            problems.append(f"terraform fmt failed (syntax error?):\n{out}")
        elif (d / ".terraform").is_dir() and f.suffix == ".tf":
            rc, out = run(["terraform", "validate", "-no-color"], d)
            if rc != 0:
                problems.append(f"terraform validate in {d.name}/:\n{out}")

    if shutil.which("tflint") and f.suffix == ".tf":
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or d)
        cfg = root / ".tflint.hcl"
        cmd = ["tflint", "--format=compact", "--no-color"]
        if cfg.exists():
            cmd += [f"--config={cfg}"]
        rc, out = run(cmd, d, timeout=60)
        # rc 2 = issues found, rc 1 = tflint error (e.g. plugins not initialised -> ignore)
        if rc == 2 and out:
            problems.append(f"tflint in {d.name}/:\n{out}")

    if problems:
        sys.stderr.write("[post-edit-terraform] Fix these before continuing:\n\n" + "\n\n".join(problems)[:6000])
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never block on our own bug; just report it
        sys.stderr.write(f"[post-edit-terraform] hook error: {e}\n")
        sys.exit(1)
