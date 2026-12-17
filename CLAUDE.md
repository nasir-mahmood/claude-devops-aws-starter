# Infra repo — AWS · Terraform · GitHub Actions

You are working in the infrastructure repository. Everything here ends up as real AWS
resources, so correctness and blast radius matter more than speed.

## Layout
- `bootstrap/` — one-time account setup (state bucket, GitHub OIDC, CI/agent roles). Humans only.
- `modules/<name>/` — reusable modules. No provider or backend blocks inside modules.
- `envs/<env>/` — root modules per environment (`dev`, `prod`). One state file each.
- `.github/workflows/` — CI: validate → plan on PR, plan → approve → apply on `main`, nightly drift check.
- `.claude/` — agents, skills, hooks, settings for this repo. Do not edit `settings.json` or `hooks/`.
- `scripts/validate.sh` — the single source of truth for "is this code OK" (fmt, validate, tflint, checkov, gitleaks).
- `tests/` — regression tests for the hooks and plan summarizer (`make test`). `docs/` — human docs.

## Golden rules (hooks enforce most of these; do not try to work around them)
1. **Never apply.** No `terraform apply/destroy/import/state *` and no mutating `aws` CLI calls.
   Changes reach AWS only through a PR → CI plan → human approval → CI apply.
2. **Local plans: `envs/dev` only.** Your AWS profile is `claude-readonly`; it can read dev state only.
   For prod, write the code and let CI produce the plan.
3. **Never read secrets or state.** No `*.tfstate`, `.env`, `~/.aws/credentials`, Secrets Manager or
   SSM SecureString values, `terraform output -json`, or raw `terraform show -json`.
   To inspect a plan, use the redacting summarizer:
   `python3 .claude/skills/terraform-plan-review/scripts/summarize_plan.py <plan.json>`
4. **Least privilege by default.** No `"Action": "*"`, no `"Resource": "*"` on write actions,
   no `0.0.0.0/0` ingress except 80/443 on public load balancers, encryption on everything.
5. **Stateful resources** (RDS, S3 with data, DynamoDB, KMS, EFS, EBS) get `prevent_destroy`
   or deletion protection. Refactors use `moved {}` blocks, never destroy/recreate.
6. If a rule blocks something you genuinely need, stop and tell the user what and why.

## Commands
```bash
./scripts/validate.sh                 # everything
./scripts/validate.sh modules/s3-secure-bucket envs/dev   # specific dirs
cd envs/dev && terraform init && terraform plan -out=tfplan && terraform show -json tfplan > plan.json
python3 .claude/skills/terraform-plan-review/scripts/summarize_plan.py envs/dev/plan.json
```

## How to work
- For any non-trivial change, use the `/infra-change` skill: design → implement → validate →
  security + cost review in parallel → plan review → PR description.
- Standards live in skills, not here: `tf-module-standards`, `aws-security-baseline`,
  `gha-pipeline-standards`, `terraform-plan-review`. Load the relevant one before writing code.
- Subagents in `.claude/agents/`: `tf-architect` (design, read-only), `tf-writer` (implement),
  `iac-security-auditor` and `cost-reviewer` (read-only reviews), `plan-reviewer`,
  `gha-pipeline-engineer`.
- Use the Terraform MCP server for provider/module docs instead of guessing argument names.
- Use the AWS MCP server (read-only) to check what actually exists before proposing changes.

## Definition of done
- `./scripts/validate.sh` passes for every directory you touched.
- `iac-security-auditor` reports no CRITICAL/HIGH findings (or each is justified in the PR).
- Module README updated (inputs/outputs/example). `CHANGELOG`-style note in the PR body.
- For `envs/dev`: a plan summary is attached. For `envs/prod`: say "plan will be produced by CI".

## In CI (`CI=true`)
- You are a reviewer, not an author: do not commit or push unless the prompt says so.
- Read only the redacted plan summaries under `./plan-summaries/`. Never request raw plan JSON.
- Keep output to one PR comment: risk level, blocking issues, suggestions.
