---
name: gha-pipeline-standards
description: Rules for GitHub Actions workflows that build, plan and apply Terraform on AWS - OIDC, permissions, environments, pinning, concurrency, artifact hygiene. Load before editing .github/.
---

# GitHub Actions standards (Terraform on AWS)

## Identity
- AWS access only via OIDC: `aws-actions/configure-aws-credentials` with `role-to-assume`.
  Role ARNs live in **variables** (`vars.AWS_PLAN_ROLE_ARN`, environment-level
  `vars.AWS_APPLY_ROLE_ARN`), not secrets — they are not sensitive, and this keeps secrets
  for real secrets.
- Separate roles: **plan** (read-only + state lock) trusted for `pull_request` and
  `ref:refs/heads/main`; **apply** per environment trusted only for
  `environment:<env>`. Claude/Bedrock role has only Bedrock invoke permissions.
- Workflow-level `permissions: {}` (deny all), then grant per job, e.g.
  `contents: read`, `id-token: write`, `pull-requests: write` only where comments are posted.

## Safety
- Never use `pull_request_target` with a checkout of the PR head.
- Never interpolate `${{ github.event.* }}` (titles, bodies, branch names) inside `run:`;
  pass via `env:` and quote `"$VAR"`.
- Fork PRs don't get secrets/OIDC — guard jobs with
  `if: github.event.pull_request.head.repo.full_name == github.repository`.
- Pin third-party actions to a full commit SHA with a version comment
  (`uses: org/action@<sha> # v4.2.1`). Let Dependabot (`github-actions` ecosystem) bump them.
- `timeout-minutes` on every job; `concurrency` group per env for anything touching state
  (`cancel-in-progress: false` for apply — never cancel a running apply).

## Terraform flow
1. **PR**: fmt check → validate → tflint → checkov → plan per env (matrix) →
   redacted summary posted as a single sticky PR comment → Claude review comment.
2. **main**: plan per env → upload the binary plan (retention 1 day) → `apply` job with
   `environment: <env>` (prod has required reviewers + wait timer) applies **that exact plan file**.
3. **Nightly**: `plan -detailed-exitcode` per env; exit 2 → open/update a drift issue.
- `TF_IN_AUTOMATION=1`, `TF_INPUT=0`, `-lock-timeout=5m`.
- Never upload plan JSON or state as artifacts. Only the redacted summary markdown.

## Environments (repo Settings → Environments)
- `dev`: no reviewers, deployment branch `main`.
- `prod`: required reviewers (2 from platform team), prevent self-review, deployment branch
  `main` only, environment variable `AWS_APPLY_ROLE_ARN`.

## Repo hygiene
- Branch protection on `main`: required checks (validate, plan), required review,
  CODEOWNERS for `.github/`, `.claude/`, `bootstrap/`, `envs/prod/`.
- Secret scanning + push protection on. Dependabot for `github-actions` and `terraform`.
