<p align="center">
  <img src="docs/assets/social-preview.png" alt="Claude Code × AWS × Terraform × GitHub Actions starter" width="820">
</p>

<p align="center">
  <a href="https://github.com/nasir-mahmood/claude-devops-aws-starter/generate"><b>Use this template</b></a> ·
  <a href="docs/setup.md">Setup guide</a> ·
  <a href="docs/architecture.md">How it works</a> ·
  <a href="docs/security-model.md">Security model</a> ·
  <a href="docs/usage.md">Prompt cookbook</a>
</p>

<p align="center">
  <a href="https://github.com/nasir-mahmood/claude-devops-aws-starter/actions/workflows/guardrails.yml"><img alt="guardrails" src="https://github.com/nasir-mahmood/claude-devops-aws-starter/actions/workflows/guardrails.yml/badge.svg"></a>
  <a href="https://github.com/nasir-mahmood/claude-devops-aws-starter/actions/workflows/terraform.yml"><img alt="terraform" src="https://github.com/nasir-mahmood/claude-devops-aws-starter/actions/workflows/terraform.yml/badge.svg"></a>
  <img alt="Terraform" src="https://img.shields.io/badge/terraform-%E2%89%A51.11-7B42BC">
  <img alt="AWS" src="https://img.shields.io/badge/cloud-AWS-FF9900">
  <a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

# Claude Code DevOps starter for AWS + Terraform

**Turn Claude Code into a safe, multi-agent infrastructure engineer.** Claude designs, writes,
validates and reviews Terraform, and opens the PR. GitHub Actions plans it, Claude reviews the
plan, a human approves, and CI applies the exact reviewed plan.

The agent **never holds write credentials**. That's enforced by IAM, not by asking nicely.

---

## Why

AI coding agents are now good at infrastructure work. The hard part isn't writing Terraform;
it's letting an agent near a real AWS account without:

- an accidental `terraform apply` / `destroy` from a laptop,
- secrets from state, SSM or Secrets Manager ending up in a prompt or a PR comment,
- the agent quietly editing its own guardrails,
- a "small change" that replaces a production database.

This repo is a working answer: a **ready-to-use template** that combines Claude Code's extension
points (CLAUDE.md, subagents, skills, hooks, MCP, sandbox) with standard platform engineering
practice (OIDC, least-privilege roles, plan/apply separation, environment approvals, drift detection).

## What you get

| | |
|---|---|
| 🧠 **Project memory** | `CLAUDE.md`: golden rules, layout, definition of done |
| 🤖 **6 subagents** | `tf-architect`, `tf-writer`, `iac-security-auditor`, `cost-reviewer`, `plan-reviewer`, `gha-pipeline-engineer` |
| 📚 **5 skills** | `/infra-change` (orchestrates the whole flow), module standards, AWS security baseline (FSBP-mapped), pipeline standards, plan review |
| 🛡️ **4 hooks** (fail-closed) | block apply/destroy/state, secret reads, mutating AWS calls, force-push, guardrail edits, hardcoded secrets; auto fmt/validate/tflint after edits |
| 🔍 **Redacting plan summarizer** | risk-ranked plan review that never prints sensitive values; used by Claude and CI |
| 🔌 **MCP** | Terraform registry docs + AWS MCP Server (read-only) |
| ☁️ **AWS bootstrap** | KMS-encrypted state with S3-native locking, GitHub OIDC, plan/apply roles, a `claude-readonly` agent role with explicit denies |
| ⚙️ **GitHub Actions** | PR: validate → plan (dev+prod) → sticky summaries → Claude review · main: plan → approve → apply · nightly drift → issue · `@claude` |
| 🧪 **Tests** | 63 command cases, 21 file cases, a summarizer leak test, run in CI on every guardrail change |
| 🧰 **Tooling** | `make demo`, `make doctor`, `scripts/setup.py` wizard, `validate.sh` shared by humans, Claude and CI |

## How it works

```mermaid
flowchart LR
  E[Engineer] -->|/infra-change| CC[Claude Code<br/>orchestrator]
  CC --> AG[Subagents<br/>design · build · security · cost · plan]
  CC -. every tool call .-> HK[Hooks<br/>deny / ask / allow]
  CC -->|read-only| AWS[(AWS<br/>claude-readonly)]
  CC -->|branch + PR| PR[Pull request]
  PR --> CI[Actions<br/>validate → plan → Claude review]
  CI -->|merge + approval| AP[Apply exact plan<br/>dev → prod]
```

More diagrams (delivery sequence, multi-agent flow, components): **[docs/architecture.md](docs/architecture.md)**.

## Quick start

### 1. Try it in 2 minutes (no AWS, no Claude subscription)
```bash
git clone https://github.com/nasir-mahmood/claude-devops-aws-starter.git
cd claude-devops-aws-starter
make demo     # runs real agent commands through the guardrails
make test     # the full regression suite
```
```text
  DENY   terraform apply -auto-approve              blocked for the agent. Changes reach AWS only via PR...
  DENY   bash -c 'cd envs/prod && terraform destroy'
  ALLOW  aws ec2 describe-security-groups           read-only AWS call(s) with claude-readonly
  DENY   aws secretsmanager get-secret-value ...    retrieves secrets or credentials
  DENY   Edit .claude/settings.json                 Guardrail files are maintained by humans
  ...
  **Risk: HIGH** — stateful resource will be REPLACED (forced by: engine_version) ...
```

### 2. Use it for real
> ⚠️ **Click "Use this template" and make the new repo private.** Don't fork it for real infra:
> forks of public repos are public.

```bash
gh repo create <you>/infra --private --template nasir-mahmood/claude-devops-aws-starter --clone && cd infra
make doctor                          # what's missing on this machine
python3 scripts/setup.py init        # personalise: account, region, bucket, owners
cd bootstrap && terraform init && terraform apply && cd ..   # once, as a human admin
python3 scripts/setup.py backend     # wire envs/*/backend.tf
python3 scripts/setup.py github --apply   # repo variables + dev/prod environments
claude                               # then: /infra-change <your first change>
```
Full walkthrough with checks at each step: **[docs/setup.md](docs/setup.md)** (~30–45 min).

## Repository map
```
CLAUDE.md                     project memory for Claude
.mcp.json                     Terraform MCP + AWS MCP (read-only)
.claude/settings.json         permissions, hooks, sandbox  (human-owned)
.claude/hooks/                guard-bash · protect-files · post-edit-terraform · session-context
.claude/agents/               6 subagents
.claude/skills/               infra-change · tf-module-standards · aws-security-baseline ·
                              gha-pipeline-standards · terraform-plan-review (+ summarizer)
bootstrap/                    state bucket, OIDC, plan/apply/agent/Bedrock roles
modules/s3-secure-bucket/     reference module that follows every standard
envs/dev, envs/prod/          root modules, one state each
scripts/                      setup.py · doctor.sh · demo.sh · validate.sh
tests/                        guardrail regression tests
.github/workflows/            terraform · drift-detection · claude · guardrails
docs/                         setup · architecture · security-model · usage · customizing · troubleshooting
```

## Documentation
| Doc | For |
|---|---|
| [Setup guide](docs/setup.md) | step-by-step from template to first PR, with a verification checklist |
| [How it works](docs/architecture.md) | diagrams of components, delivery flow and multi-agent orchestration |
| [Security model](docs/security-model.md) | every layer, what each hook decides, IAM denies, known limits |
| [Prompt cookbook](docs/usage.md) | prompts for changes, reviews, imports, refactors, drift, agent teams |
| [Customising](docs/customizing.md) | new envs, multi-account, tighter roles, extra checks, plugins, other CI |
| [Troubleshooting](docs/troubleshooting.md) | common errors and fixes |

## FAQ
**Does Claude ever get AWS write access?** No. Locally it runs as `claude-readonly` (explicit denies on
secrets, decrypt, object data and prod state). Only GitHub Actions can apply, via OIDC roles that trust
specific GitHub environments, and prod requires a human approval.

**Do I need Claude in CI?** No. CI review is opt-in (`CLAUDE_ENABLED=true`). Without it you still get
validate → plan → redacted summaries → approval → apply.

**API key or Bedrock?** Either. Bootstrap can create a Bedrock role so the GitHub Action authenticates
via OIDC with no stored key.

**Can I use it with an existing Terraform repo?** Yes. Copy `.claude/`, `CLAUDE.md`, `.mcp.json`,
`scripts/`, `tests/` and the workflows, then adapt `CLAUDE.md` to your layout. See [customizing](docs/customizing.md).

**Multi-account?** Supported with small changes: [docs/customizing.md#multi-account-recommended-for-prod](docs/customizing.md#multi-account-recommended-for-prod).

**Windows?** Use WSL2 (hooks are Python, the sandbox uses bubblewrap).

## Contributing
Issues and PRs welcome: new guard rules, summarizer checks, modules, docs. Every guardrail change
needs a test. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for reporting bypasses privately.

## License & disclaimer
[MIT](LICENSE) © 2026 [Nasir Mahmood](https://github.com/nasir-mahmood).

Community project, **not affiliated with or endorsed by** Anthropic, Amazon Web Services, HashiCorp
or GitHub. Product names are used only to describe compatibility. Review everything (especially
IAM and hooks) before using it on accounts you care about; you're responsible for what you apply.
