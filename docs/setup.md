# Setup guide

From zero to "Claude opens a PR, CI plans it, a human approves, CI applies" in about 30–45 minutes.

> **Use the template, don't fork, for real infrastructure.** A fork of a public repo is public
> and can't be made private. Click **Use this template → Create a new repository → Private**.
> Fork only if you want to contribute back to the starter itself.

**Contents**
1. [Prerequisites](#1-prerequisites)
2. [Create your copy](#2-create-your-copy)
3. [Try it locally (no AWS)](#3-try-it-locally-no-aws)
4. [Personalise](#4-personalise)
5. [Bootstrap AWS](#5-bootstrap-aws)
6. [Wire the backend & lock providers](#6-wire-the-backend--lock-providers)
7. [Configure GitHub](#7-configure-github)
8. [Claude in CI](#claude)
9. [Claude Code on your laptop](#9-claude-code-on-your-laptop)
10. [Your first change](#10-your-first-change)
11. [Verification checklist](#11-verification-checklist)

---

## 1. Prerequisites

| Tool | Why | Required |
|---|---|---|
| Git, Python ≥ 3.9 | hooks + scripts (stdlib only) | yes |
| Terraform ≥ 1.11 | S3-native state locking | yes |
| AWS CLI v2 | profiles, SSO | yes |
| [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) | the agent | yes |
| `gh` (GitHub CLI) | automated GitHub config | recommended |
| `uv` | runs the AWS MCP proxy | recommended |
| Docker | runs the Terraform MCP server | recommended |
| tflint, checkov, gitleaks, pre-commit | validation | recommended |
| bubblewrap + socat (Linux/WSL) | Bash sandbox | recommended |

Works on macOS, Linux and Windows via WSL2. Run `make doctor` at any point to see what's missing.

**AWS:** an account where you (a human) have admin rights for the one-time bootstrap. A
dedicated sandbox/dev account is ideal for the first run.

## 2. Create your copy

```bash
# Option A (recommended): GitHub UI → "Use this template" → Private → then:
git clone git@github.com:<you>/<your-infra-repo>.git && cd <your-infra-repo>

# Option B: GitHub CLI
gh repo create <you>/<your-infra-repo> --private --template nasir-mahmood/claude-devops-aws-starter --clone
cd <your-infra-repo>
```

Your first push to `main` runs only `validate` and `guardrails`; plan/apply/drift stay skipped
(with a notice) until AWS is configured in step 7, so the checks start green.

## 3. Try it locally (no AWS)

```bash
make demo    # feeds real agent commands through the hooks + shows a redacted plan review
make test    # 63 command cases, 21 file cases, summarizer leak test
```

## 4. Personalise

```bash
python3 scripts/setup.py init
```
It asks for (and validates) GitHub owner/repo, AWS account ID, region, a name prefix, the state
bucket name, owner/cost-center tags and the CODEOWNERS handle, then updates:

- `envs/*/terraform.tfvars`, `envs/*/backend.tf` (bucket, region)
- `bootstrap/terraform.tfvars` (created from the example)
- `.github/CODEOWNERS`
- `.claude/settings.local.json` (sets `AWS_PROFILE=claude-readonly`; git-ignored)

Non-interactive: `python3 scripts/setup.py init --account-id 123456789012 --region eu-west-1 --yes`.
Preview first with `--dry-run`. Review with `git diff`, then commit.

## 5. Bootstrap AWS

Run **as a human with admin credentials** (Claude can't, by design):

```bash
cd bootstrap
# optional: edit terraform.tfvars → agent_trusted_principal_arns, enable_bedrock_role, environments
terraform init
terraform plan        # read it: 1 bucket + KMS key, OIDC provider, 4–5 IAM roles
terraform apply
cd ..
```

Creates:

| Resource | Purpose |
|---|---|
| S3 bucket + KMS key | Terraform state, versioned, TLS-only, S3-native locking (`use_lockfile`) |
| GitHub OIDC provider | short-lived CI credentials, no stored AWS keys |
| `gha-terraform-plan` | read-only + state read + lock files; trusted for PRs and `main` |
| `gha-terraform-apply-<env>` | trusted **only** for GitHub environment `<env>` |
| `claude-readonly` | the role Claude uses on laptops (see [security model](security-model.md)) |
| `gha-claude-bedrock` (optional) | Claude GitHub Action via Bedrock, no API key |

Then move bootstrap's own state into the new bucket: uncomment the `backend "s3"` block in
`bootstrap/versions.tf`, fill it from `terraform -chdir=bootstrap output`, and run
`terraform -chdir=bootstrap init -migrate-state`.

## 6. Wire the backend & lock providers

```bash
python3 scripts/setup.py backend     # fills bucket + kms_key_id in envs/*/backend.tf
make lock                            # .terraform.lock.hcl for linux + macOS (commit them)
make validate
git add -A && git commit -m "chore: configure backend and lock providers" && git push
```

## 7. Configure GitHub

```bash
gh auth login
python3 scripts/setup.py github             # prints the exact commands
python3 scripts/setup.py github --apply     # runs them
```
This sets repo variables `AWS_REGION`, `AWS_PLAN_ROLE_ARN`, creates environments `dev` and
`prod` (prod requires your approval, deploys only from `main`) and sets `AWS_APPLY_ROLE_ARN`
per environment. With 2+ people, add `--prevent-self-review`.

Then in **Settings** (manual, one-time):
- **Branches → main → protection:** require PR, required checks `validate`, `plan (dev)`, `plan (prod)`, require CODEOWNERS review.
- **Code security:** secret scanning + push protection on; Dependabot alerts on.
- **Actions → General:** "Read repository contents" default token permissions.
- Pin actions to commit SHAs (`npx pin-github-action .github/workflows/*.yml` or `pinact run`); Dependabot keeps them fresh.

<a id="claude"></a>
## 8. Claude in CI (optional, recommended)

Claude review on PRs, `@claude` on issues/PRs and drift triage are **opt-in**:
set repo variable `CLAUDE_ENABLED=true` and pick one auth method:

| Method | Steps |
|---|---|
| **Claude API key** | Install the [Claude GitHub App](https://github.com/apps/claude) (or run `/install-github-app` in Claude Code) and add secret `ANTHROPIC_API_KEY` |
| **Claude subscription** | `claude setup-token`, store as secret `CLAUDE_CODE_OAUTH_TOKEN`, and change `anthropic_api_key:` to `claude_code_oauth_token:` in the workflows |
| **Amazon Bedrock (no stored key)** | `enable_bedrock_role = true` in bootstrap → variables `CLAUDE_USE_BEDROCK=true`, `CLAUDE_BEDROCK_ROLE_ARN`, and `CLAUDE_MODEL` = a Bedrock inference-profile ID you have access to |

Optional: `CLAUDE_DRIFT_TRIAGE=true` to have Claude comment a triage on drift issues.

## 9. Claude Code on your laptop

```bash
terraform -chdir=bootstrap output -raw aws_config_snippet >> ~/.aws/config   # then set source_profile
aws sts get-caller-identity --profile claude-readonly                        # should show claude-readonly
pip install pre-commit && pre-commit install
claude
```
In Claude Code:
1. Accept the workspace trust prompt **after** reviewing `.claude/hooks/` and `.claude/settings.json`.
2. Approve the project MCP servers (`terraform`, `aws-mcp`); check with `/mcp`.
3. Look at `/hooks`, `/permissions`, `/agents` and `/sandbox` once so you know what's active.
4. Try: `terraform apply` → you should see it blocked by `guard-bash`.

## 10. Your first change

```
/infra-change Add a second bucket "reports" using modules/s3-secure-bucket, dev only,
with 30-day noncurrent version expiry.
```
Watch it design → implement → validate → run the security and cost reviewers in parallel → plan dev →
write the PR body. Push the branch, open the PR, and see the plan summaries and Claude's review
appear as comments. Merge → dev applies; prod waits for your approval.

## 11. Verification checklist

- [ ] `make doctor` → no ✘
- [ ] `make test` and `make validate` pass
- [ ] `aws sts get-caller-identity --profile claude-readonly` works; `aws secretsmanager get-secret-value ... --profile claude-readonly` is **AccessDenied**
- [ ] In Claude Code, `terraform apply` and `cat envs/dev/terraform.tfstate` are blocked
- [ ] PR shows `plan (dev)` / `plan (prod)` sticky comments (and Claude review if enabled)
- [ ] Merge to `main` applies dev automatically and pauses prod for approval
- [ ] `drift-detection` succeeds when run manually (Actions → drift-detection → Run workflow)

Stuck? See [troubleshooting](troubleshooting.md).
