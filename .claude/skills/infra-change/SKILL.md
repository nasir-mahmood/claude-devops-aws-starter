---
name: infra-change
description: End-to-end workflow for any AWS/Terraform change - design, implement, validate, parallel security and cost review, plan review, PR. Use for new modules, new resources, or risky edits.
---

# /infra-change — orchestrated infrastructure change

You are the **orchestrator**. Delegate to subagents, keep your own context for decisions,
and gate each phase. Do not skip gates to save time.

## Phase 0 — Frame (you)
- Restate the request as: goal, envs affected (`dev` default), constraints, out of scope.
- `git checkout -b <feat|fix|chore>/<short-desc>` if on `main`.
- If the request is ambiguous in a way that changes the design (e.g. public vs private,
  single vs multi-AZ, which account), ask now — max 3 questions — then continue.

## Phase 1 — Design → `tf-architect`
Give it the framed request. Gate: show the user the design summary (goal, resources,
security controls, blast radius, open questions). **Wait for approval** if any of these are
true: new IAM trust relationship, public exposure, stateful resource replaced/destroyed,
prod affected, or open questions exist. Otherwise continue and say so.

## Phase 2 — Implement → `tf-writer`
Pass the approved implementation checklist. Gate: `./scripts/validate.sh <touched dirs>`
passes (you run it yourself to confirm; do not trust a summary).

## Phase 3 — Review in parallel → `iac-security-auditor` + `cost-reviewer`
Launch both in the same turn. Gate:
- Any CRITICAL/HIGH security finding → send the specific findings back to `tf-writer`, then
  re-run the auditor. Max 2 loops, then stop and report to the user.
- Cost: just report; do not block unless the user set a budget.

## Phase 4 — Plan → `plan-reviewer`
- dev: `terraform -chdir=envs/dev init` → `plan -out=tfplan` →
  `terraform -chdir=envs/dev show -json tfplan > envs/dev/plan.json` → hand the path to
  `plan-reviewer`. Delete `tfplan`/`plan.json` afterwards (`rm envs/dev/tfplan envs/dev/plan.json`).
- prod: do not plan locally. State "prod plan will be produced by CI on the PR".
Gate: verdict must be `SAFE TO APPLY` or `APPLY WITH CARE` with reasons.

## Phase 5 — Ship (you)
- Stage only the intended files; show `git diff --stat`.
- Commit with a conventional message (`feat(s3): ...`). Ask before pushing.
- Write the PR body using this template and print it (or `gh pr create` if the user agrees):

```markdown
## What
<one paragraph>
## Why
<ticket / reason>
## Blast radius
Envs: dev | prod   Replaces/destroys: <none | list>   Stateful: <none | list + protection>
## Security review
<auditor verdict + any justified skips>
## Cost
<range + biggest item>
## Plan
dev: <summary counts + risk>  prod: produced by CI
## Rollback
<how to revert>
```

## Always
- Never apply. Never read state/secrets/raw plan JSON. Hooks enforce this; don't fight them.
- If a hook blocks something you believe is necessary, stop and explain to the user.
