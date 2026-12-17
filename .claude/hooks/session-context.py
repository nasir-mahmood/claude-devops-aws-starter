#!/usr/bin/env python3
"""SessionStart hook: prints context that Claude Code adds to the session.

Shows branch, tool versions and the AWS identity in use, and warns loudly when the
session is NOT running as the read-only agent role.
"""
from __future__ import annotations

import os
import shutil
import subprocess

AGENT_PROFILE = "claude-readonly"


def sh(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def main():
    lines = ["## Session context (.claude/hooks/session-context.py)"]
    branch = sh(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    lines.append(f"- Git branch: `{branch or 'unknown'}`")
    if branch in ("main", "master"):
        lines.append("  - WARNING: on the default branch. Create a feature branch before editing: "
                     "`git checkout -b <type>/<short-desc>`.")
    dirty = sh(["git", "status", "--porcelain"])
    if dirty:
        lines.append(f"- Uncommitted changes: {len(dirty.splitlines())} file(s)")

    tf = sh(["terraform", "version"]).splitlines()
    lines.append(f"- Terraform: {tf[0] if tf else 'NOT INSTALLED'}")
    for tool in ("tflint", "checkov", "gitleaks"):
        lines.append(f"- {tool}: {'yes' if shutil.which(tool) else 'missing (scripts/validate.sh will skip it)'}")

    profile = os.environ.get("AWS_PROFILE", "")
    arn = sh(["aws", "sts", "get-caller-identity", "--query", "Arn", "--output", "text"]) if shutil.which("aws") else ""
    lines.append(f"- AWS_PROFILE: `{profile or '(unset)'}`  identity: `{arn or 'unavailable (not logged in?)'}`")
    if profile != AGENT_PROFILE:
        lines.append(f"  - WARNING: not using `{AGENT_PROFILE}`. Treat every AWS call as if it could mutate. "
                     "Prefer the read-only agent profile.")
    if arn and any(k in arn for k in ("Admin", "admin", "PowerUser", ":root")):
        lines.append("  - WARNING: identity looks privileged. Do not run any AWS or Terraform command "
                     "that is not read-only.")

    lines += [
        "",
        "Rules: no apply/destroy/state/import; local plans in envs/dev only; never read state, secrets or raw "
        "plan JSON; changes go through PR -> CI plan -> approval -> CI apply. Use /infra-change for changes.",
    ]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
