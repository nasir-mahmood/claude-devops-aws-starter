# Security model

**Principle: assume the agent can be wrong or manipulated; make the worst outcome a blocked
command or a bad PR, never a changed AWS account.**

## Layers

| # | Layer | Enforced by | Stops | Bypassable by the agent? |
|---|---|---|---|---|
| 1 | `claude-readonly` IAM role | AWS IAM | any write; secret values; KMS decrypt; S3 object data; prod state | **No** |
| 2 | CI-only apply | GitHub + OIDC trust | apply from laptops | No |
| 3 | `prod` environment reviewers | GitHub | unreviewed prod changes | No |
| 4 | Apply roles trust only `environment:<env>` | AWS IAM | a PR job assuming apply rights | No |
| 5 | PreToolUse hooks (fail-closed) | Claude Code | dangerous commands, secret reads, guardrail edits, hardcoded secrets | Guardrail |
| 6 | Permission rules (deny → ask → allow) | Claude Code | same, second net | Guardrail |
| 7 | Bash sandbox | OS (Seatbelt / bubblewrap) | writes outside repo, unexpected egress | Guardrail |
| 8 | Redacting summarizer | this repo | sensitive values reaching the model / PRs | — |
| 9 | CODEOWNERS on `.claude/`, `.github/`, `bootstrap/`, `envs/prod/` | GitHub | silent weakening of guardrails | No |

## The `claude-readonly` role
- `ReadOnlyAccess` for describe/list/get of metadata, logs and metrics.
- Allow: read `envs/dev/*` state, write `envs/dev/*.tflock`, use the state KMS key **only via S3**.
- **Explicit Deny:** `secretsmanager:GetSecretValue`, `ssm:GetParameter*`, `ssm:StartSession`,
  `ssm:SendCommand`, `kms:Decrypt` (except the state key), `s3:GetObject` everywhere except dev state
  (so prod state is unreadable), DynamoDB/Athena/SQS/Kinesis data reads, `lambda:GetFunction`,
  `ec2:GetPasswordData`, `iam:CreateAccessKey`, `sts:GetSessionToken`, `cloudformation:GetTemplate`.
- Trust: your Identity Center roles (`agent_trusted_principal_arns`) or, by default, principals in the account.

## Hooks — what they decide (all covered by tests)

**`guard-bash.py`** — parses the command with `shlex`, unwraps `bash -c`, `xargs`, `env`,
`timeout`, `VAR=x`, and checks each sub-command:
- **deny:** `terraform apply|destroy|import|state *|output|console|taint|force-unlock`; local `plan` in `envs/prod`;
  raw `terraform show -json` to stdout; reading state/credentials/keys/raw plan files;
  `aws secretsmanager get-secret-value`, `aws ssm get-parameter*`, `aws configure export-credentials`;
  any non-read AWS verb; `kubectl`/`helm` mutations on prod contexts; `kubectl get secret -o yaml`;
  force-push, push to `main`, `commit --no-verify`, changing `core.hooksPath`; `rm` of `/`, `~`, outside repo;
  `curl | sh`, uploading files with curl; `env`/`printenv` dumps; `sudo`; docker mounts of `~/.aws`/socket.
- **ask:** patterns hidden in `$(...)`/strings, `eval`/`source`, AWS calls with another profile,
  data reads (`dynamodb scan`, `s3 cp`), `kubectl`/`helm` mutations on non-prod, `git reset --hard`.
- **allow (no prompt):** read-only `aws describe-*/list-*/get-*` with `claude-readonly`, when every
  sub-command in the line is such a call.

**`protect-files.py`** — deny read/write of state, credentials, keys, `secrets*.tfvars`, raw plan
files; deny edits to `.claude/settings*.json` and `.claude/hooks/`; deny writes outside the repo;
deny content with AWS keys, private keys, GitHub/Slack tokens or literal passwords in HCL;
ask for `.github/workflows/`, `bootstrap/`, `backend.tf`, lock files, CODEOWNERS.

**`post-edit-terraform.py`** — `terraform fmt`, `validate` (if initialised) and `tflint` after every
`.tf` edit; problems are fed back to Claude (exit 2).

**`session-context.py`** — injects branch, tool versions and AWS identity; warns loudly when not on
`claude-readonly` or on `main`.

Every deny/ask is appended to `.claude/logs/guard.jsonl` (git-ignored) for audit.

## CI hardening
- Workflow-level `permissions: {}`; minimal per job. `persist-credentials: false` on checkouts.
- Fork PRs skip OIDC/secrets jobs. `@claude` only for OWNER/MEMBER/COLLABORATOR, checked before credentials.
- No `${{ github.event.* }}` interpolated into `run:`.
- Apply uses the **exact** plan artifact from the same run (1-day retention); stale plans fail.
- Concurrency per env; running applies are never cancelled.

## Known limits (honest list)
- **The plan role can read all state** (needed to plan prod). A PR that edits the workflow could
  exfiltrate it before review. Mitigate with CODEOWNERS on `.github/`, required reviews, and keeping
  secrets out of state (`manage_master_user_password`, Secrets Manager references).
- The binary plan artifact contains sensitive values for up to 1 day. Encrypt it with KMS or
  re-plan inside the apply job if that's unacceptable.
- `terraform init/plan` and `aws` run outside the Bash sandbox (they need your AWS config). They're
  still covered by hooks, permission rules and the read-only role.
- Hooks are guardrails. Anyone with shell access on the laptop can disable them; the IAM role and
  CI gates are what actually protect your account.
