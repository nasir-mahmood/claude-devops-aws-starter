---
name: terraform-plan-review
description: Produce and review Terraform plans safely - redacting summarizer, risk rules, apply verdicts. Use when a plan is generated, a plan summary is in a PR, or someone asks if a change is safe.
allowed-tools: Bash(python3 .claude/skills/terraform-plan-review/scripts/summarize_plan.py *), Read, Grep, Glob
---

# Terraform plan review

## Produce (dev only, locally)
```bash
cd envs/dev
terraform init -input=false
terraform plan -input=false -lock-timeout=5m -out=tfplan
terraform show -json tfplan > plan.json            # never print this to the terminal
python3 ../../.claude/skills/terraform-plan-review/scripts/summarize_plan.py plan.json --label dev
rm -f tfplan plan.json                              # contain sensitive values
```
In CI the same script writes `plan-summaries/<env>.md`; review those, never raw JSON.

## What the summarizer guarantees
- Sensitive and secret-looking values are never printed; policy documents are analysed but
  not shown; only short scalar diffs (e.g. `instance_type: "t3.small" -> "m6i.large"`).
- Risk = highest finding: **HIGH** (stateful destroy/replace, public exposure, wildcard IAM,
  OIDC trust without `sub`, encryption/logging/deletion-protection disabled), **MEDIUM**
  (any other destroy/replace, IAM changes, write actions on `*`, drift, >50 changes), **LOW**.
- `--fail-on high` returns exit code 3 for CI gating.

## Review checklist
1. Do the counts match what the PR claims? Unexpected addresses = drift or a mistake.
2. Every `replace`: what forces it (`forced by:` in findings)? Could `moved {}`,
   `ignore_changes`, or `create_before_destroy` avoid it? Is downtime acceptable?
3. Every `delete` of something stateful: is there a backup/snapshot and explicit approval?
4. IAM/SG/KMS/S3-policy changes: who gains access to what? Smallest possible scope?
5. Drift section: decide per resource — codify (update code) or revert (re-apply code).
6. `(known after apply)` attributes that trigger replacement deserve extra suspicion.

## Verdicts
- `SAFE TO APPLY` — LOW risk, counts match intent.
- `APPLY WITH CARE` — MEDIUM, or HIGH that is intended and mitigated (state the mitigation
  and an apply window/rollback).
- `DO NOT APPLY` — any unintended destroy/replace, unexplained drift, public exposure,
  wildcard IAM, or a plan that errored.
