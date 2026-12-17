# Daily use — prompt cookbook

Tips that make the biggest difference:
- **Give constraints and a definition of done**, not just a goal.
- **Ask for a plan first** on anything non-trivial (Shift+Tab → plan mode, or `/infra-change`).
- **Name the agent** when you want a specific specialist; Claude delegates on its own otherwise.
- **Keep sessions focused**: one change per branch/session; `/clear` between unrelated tasks.

## End-to-end change
```
/infra-change Add a private ECR repository module for service "payments": scan on push,
immutable tags, KMS encryption, lifecycle keeping the last 30 images. Wire into dev only.
```

## Design only
```
Use the tf-architect agent: internal ALB + ECS Fargate service in the existing VPC's private
subnets, reachable only from 10.20.0.0/16. Give me the design, blast radius and open questions.
Don't write code yet.
```

## Reviews before you push
```
Run iac-security-auditor and cost-reviewer in parallel on my branch and summarise blockers.
```

## Plan review
```
Plan envs/dev and have plan-reviewer give me a go/no-go.
```
For prod, push the branch: CI posts the prod plan summary and Claude's review on the PR.

## Reality vs code (read-only AWS MCP)
```
Using the AWS MCP, list security groups in us-east-1 that allow 0.0.0.0/0 on ports other than
443, and tell me which ones are not managed by this repo.
```
```
Which IAM roles in this account have AdministratorAccess attached, and when were they last used?
```

## Refactors without destroy/recreate
```
Rename module "artifacts_bucket" to "build_artifacts" in envs/dev. Use moved blocks so the
plan shows zero destroys. Prove it with a dev plan summary.
```

## Import existing resources
```
There's a manually created bucket "acme-legacy-logs". Write an import block + resource config
that matches it exactly (check with the AWS MCP), so the dev plan shows 1 import and 0 changes.
```

## Pipelines
```
Use gha-pipeline-engineer to add an infracost job to terraform.yml that comments the monthly
cost diff on PRs. Keep permissions minimal.
```

## Incidents and drift
```
Drift issue #42 says aws_security_group.legacy changed. Find out what changed and propose
whether to codify or revert, with the exact code change.
```

## On GitHub (`CLAUDE_ENABLED=true`)
```
@claude the prod plan replaces aws_db_instance.main — find out why and propose a fix that avoids replacement
```

## Agent teams (experimental)
For large parallel builds (network + compute + observability at once), add
`"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"` to the `env` block of `.claude/settings.local.json`, then:
```
Create an agent team: lead = orchestrator using /infra-change rules; teammates: one for
modules/vpc-baseline, one for modules/ecs-service, one for modules/observability;
iac-security-auditor reviews each before the lead merges. dev only.
```
Each teammate has its own context window, so token cost scales with team size; plain subagents
are enough for most changes.
