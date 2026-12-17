# Security policy

## Reporting a vulnerability
Please report privately via **GitHub → Security → Report a vulnerability**
(`https://github.com/nasir-mahmood/claude-devops-aws-starter/security/advisories/new`).
Do not open a public issue for: a hook bypass, a way to make the summarizer leak a sensitive
value, an IAM policy that grants more than documented, or a workflow injection.

You'll get an acknowledgement within 7 days. Fixes ship with a regression test in `tests/`.

## Scope and threat model
This starter assumes an AI coding agent can make mistakes or be steered by untrusted content
(prompt injection in a README, an issue, a tool result). It is designed so that the worst case
is **a blocked command or a bad PR**, not a changed AWS account:

| Control | Type | Notes |
|---|---|---|
| `claude-readonly` IAM role | **Boundary** | Explicit denies on secret values, KMS decrypt, object data, prod state |
| CI-only apply + `prod` environment reviewers | **Boundary** | Enforced by GitHub/AWS, not by the agent |
| PreToolUse hooks, permission rules, Bash sandbox | Guardrails | Reduce mistakes; can be bypassed by a determined actor with shell access |
| Redacting plan summarizer | Data minimisation | Sensitive values never reach the model or PR comments |

Hook bypasses are still treated as security bugs — please report them.

## Before you trust this repo in Claude Code
Hooks are code that runs on your machine. Read `.claude/hooks/*.py` and `.claude/settings.json`
before accepting the workspace-trust prompt. They use the Python standard library only.

## Supported versions
Only the latest release on `main` receives fixes.
