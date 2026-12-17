#!/usr/bin/env python3
"""PreToolUse guard for file tools (Read, Edit, Write, MultiEdit, NotebookEdit).

- Blocks reading state, credentials, keys and raw plan files.
- Blocks the agent from editing its own guardrails (.claude/settings*.json, .claude/hooks/).
- Asks before edits to CI workflows, bootstrap, backend config and lock files.
- Blocks writes outside the project directory.
- Scans new content for hardcoded secrets (AWS keys, private keys, literal passwords in HCL).

Fails CLOSED on internal errors. Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from fnmatch import fnmatch
from pathlib import Path

SECRET_PATHS = [
    "*.tfstate", "*.tfstate.*", "*/.terraform/*", "*/.env", "*/.env.*", "*.pem", "*.key",
    "*.p12", "*.pfx", "*/.aws/credentials", "*/.aws/sso/cache/*", "*/.aws/cli/cache/*",
    "*/.ssh/*", "*/credentials.tfrc.json", "*/secrets*.tfvars", "*/secret*.tfvars",
    "*/.kube/config",
]
PLAN_FILES = ["*/tfplan*", "*/plan*.json"]

DENY_EDIT = [".claude/settings.json", ".claude/settings.local.json", ".claude/hooks/*"]
ASK_EDIT = {
    ".github/workflows/*": "CI workflows are supply-chain sensitive",
    "bootstrap/*": "bootstrap manages IAM/OIDC trust for the whole account",
    "*/backend.tf": "backend changes can orphan or overwrite state",
    "*/.terraform.lock.hcl": "prefer `terraform init -upgrade` over hand-editing the lock file",
    ".github/CODEOWNERS": "ownership rules gate reviews",
}

CONTENT_SECRETS = [
    (re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), "an AWS access key ID"),
    (re.compile(r"aws_secret_access_key\s*[=:]\s*['\"]?[A-Za-z0-9/+]{40}"), "an AWS secret key"),
    (re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |)PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"), "a GitHub token"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "a Slack token"),
]
# literal secrets in HCL: password = "hunter2"  (var./data./random_ refs are fine)
HCL_LITERAL_SECRET = re.compile(
    r"^\s*(password|master_password|secret|secret_key|api_key|token|private_key)\s*=\s*\"(?!\$\{)[^\"]{4,}\"",
    re.I | re.M,
)


def decide(kind: str, reason: str, path: str, project: Path):
    try:
        d = project / ".claude" / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "guard.jsonl", "a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "hook": "protect-files",
                                "decision": kind, "reason": reason, "path": path}) + "\n")
    except OSError:
        pass
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": kind,
        "permissionDecisionReason": f"[protect-files] {reason}",
    }}))
    sys.exit(0)


def matches(rel: str, abs_: str, patterns) -> bool:
    for p in patterns:
        if fnmatch(rel, p) or fnmatch("/" + rel, p) or fnmatch(abs_, p) or fnmatch(rel, p.lstrip("*/")):
            return True
    return False


def main():
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    if not path:
        sys.exit(0)
    cwd = Path(data.get("cwd") or os.getcwd())
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd).resolve()
    p = Path(os.path.expanduser(path))
    if not p.is_absolute():
        p = cwd / p
    abs_p = Path(os.path.normpath(str(p)))
    try:
        rel = str(abs_p.resolve().relative_to(project)) if abs_p.exists() else str(abs_p.relative_to(project))
        inside = True
    except ValueError:
        rel, inside = str(abs_p), False
    abs_s = str(abs_p)

    if matches(rel, abs_s, SECRET_PATHS):
        decide("deny", f"`{rel}` is state, a credential or a key; the agent may not read or write it.", rel, project)

    if tool == "Read":
        if matches(rel, abs_s, PLAN_FILES):
            decide("deny", "Raw plan files contain sensitive values. Run "
                   "`python3 .claude/skills/terraform-plan-review/scripts/summarize_plan.py <plan.json>`.",
                   rel, project)
        sys.exit(0)

    # ---- write-type tools ----
    if not inside:
        decide("deny", f"Writing outside the project ({abs_s}) is blocked.", rel, project)
    if matches(rel, abs_s, DENY_EDIT):
        decide("deny", "Guardrail files (.claude/settings*.json, .claude/hooks/) are maintained by humans. "
               "Propose the change in chat instead.", rel, project)

    content = "\n".join(str(ti.get(k, "")) for k in ("content", "new_string", "new_source"))
    for e in ti.get("edits") or []:
        content += "\n" + str(e.get("new_string", ""))
    for pat, label in CONTENT_SECRETS:
        if pat.search(content):
            decide("deny", f"The new content appears to contain {label}. Use Secrets Manager/SSM and a data "
                   "source or variable instead of hardcoding.", rel, project)
    if rel.endswith((".tf", ".tfvars")) and HCL_LITERAL_SECRET.search(content):
        decide("deny", "Literal secret value in HCL. Use `manage_master_user_password = true`, a "
               "random_password resource, or a Secrets Manager data source.", rel, project)

    for pat, why in ASK_EDIT.items():
        if matches(rel, abs_s, [pat]):
            decide("ask", f"Editing `{rel}`: {why}. Confirm.", rel, project)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"[protect-files] hook error ({type(e).__name__}: {e}); blocked."}}))
        sys.exit(0)
