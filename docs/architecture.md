# How it works

## Components

```mermaid
flowchart LR
  subgraph Laptop["Engineer laptop"]
    CC["Claude Code<br/>(orchestrator)"]
    SA["Subagents<br/>architect · writer · security · cost · plan · pipeline"]
    SK["Skills<br/>/infra-change · standards · plan review"]
    HK["Hooks<br/>guard-bash · protect-files · post-edit · session"]
    MCP["MCP servers<br/>Terraform registry · AWS (read-only)"]
    CC --> SA
    CC --> SK
    CC -. every tool call .-> HK
    CC --> MCP
  end
  subgraph AWS["AWS account"]
    RO["claude-readonly role"]
    ST[("State bucket<br/>KMS + S3 lock")]
    PL["gha-terraform-plan"]
    AP["gha-terraform-apply-dev / -prod"]
  end
  subgraph GH["GitHub"]
    PR["Pull request"]
    WF["Actions: validate → plan → Claude review<br/>main: plan → approve → apply"]
  end
  MCP -->|describe / list| RO
  CC -->|plan dev only| RO
  RO -->|read dev state| ST
  CC -->|git push + PR| PR
  PR --> WF
  WF -->|OIDC| PL
  WF -->|OIDC, environment-gated| AP
  PL --> ST
  AP --> ST
```

## Delivery flow

```mermaid
sequenceDiagram
  autonumber
  actor Dev as Engineer
  participant CC as Claude Code (read-only)
  participant GH as GitHub PR
  participant CI as GitHub Actions
  participant AWS as AWS
  Dev->>CC: /infra-change "add X"
  CC->>CC: design → implement → validate.sh → security+cost review → dev plan
  CC->>GH: branch + PR body
  GH->>CI: pull_request
  CI->>CI: validate (fmt, tflint, checkov)
  CI->>AWS: plan dev + prod (plan role, OIDC)
  CI->>GH: redacted plan summaries (sticky comments)
  CI->>GH: Claude review: SAFE / WITH CARE / DO NOT APPLY
  Dev->>GH: review + merge
  GH->>CI: push main
  CI->>AWS: plan → apply dev (exact plan file)
  CI-->>Dev: prod waits for environment approval
  Dev->>CI: approve
  CI->>AWS: apply prod (exact plan file)
  Note over CI,AWS: Nightly: plan -detailed-exitcode → drift issue (+ Claude triage)
```

## /infra-change (multi-agent orchestration)

```mermaid
flowchart TD
  A["Phase 0 · Frame<br/>goal, envs, constraints, branch"] --> B["Phase 1 · tf-architect<br/>design, blast radius, open questions"]
  B -->|risky? ask human| B2{{"Approval gate"}}
  B2 --> C["Phase 2 · tf-writer<br/>implement + validate.sh"]
  C --> D1["iac-security-auditor"]
  C --> D2["cost-reviewer"]
  D1 -->|CRITICAL/HIGH → fix, max 2 loops| C
  D1 --> E["Phase 4 · plan-reviewer<br/>dev plan via redacting summarizer"]
  D2 --> E
  E --> F["Phase 5 · commit + PR body<br/>(ask before push)"]
```

The orchestrator (your main Claude Code session) keeps the decisions; subagents get isolated
context windows and narrow tool lists, so a long security review doesn't flood the main context.

## Where each piece lives

| Path | Role | Who edits it |
|---|---|---|
| `CLAUDE.md` | always-loaded project memory: rules, layout, definition of done | team (CODEOWNERS) |
| `.claude/settings.json` | permissions allow/ask/deny, hooks wiring, sandbox | humans only (agent is blocked) |
| `.claude/settings.local.json` | per-machine: `AWS_PROFILE`, region | each engineer (git-ignored) |
| `.claude/hooks/` | deterministic guardrails | humans only + tests |
| `.claude/agents/` | subagent definitions (role, tools, model) | team |
| `.claude/skills/` | reusable playbooks loaded on demand | team |
| `.mcp.json` | project MCP servers (approved per user) | team |
| `scripts/validate.sh` | one definition of "valid", used locally, by Claude and CI | team |
| `tests/` | regression tests for the guardrails | team |

## Why the plan summarizer exists
`terraform show -json` contains sensitive values in plain text (they're only masked in the
human-readable output). The summarizer reads the JSON, honours `before_sensitive` /
`after_sensitive`, redacts secret-looking attribute names, analyses policy documents without
printing them, and emits a short risk-ranked markdown review. CI posts that — never the JSON —
and Claude reviews only that.
