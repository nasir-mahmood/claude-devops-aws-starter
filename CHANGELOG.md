# Changelog

All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning: [SemVer](https://semver.org/).

## [0.1.0] - 2026-12-16
### Added
- Claude Code project setup: `CLAUDE.md`, `.mcp.json` (Terraform MCP + AWS MCP read-only), permission rules, Bash sandbox.
- Hooks (Python stdlib, fail-closed): `guard-bash`, `protect-files`, `post-edit-terraform`, `session-context`.
- Subagents: tf-architect, tf-writer, iac-security-auditor, cost-reviewer, plan-reviewer, gha-pipeline-engineer.
- Skills: `/infra-change` orchestrator, tf-module-standards, aws-security-baseline, gha-pipeline-standards, terraform-plan-review with a redacting plan summarizer.
- `bootstrap/`: KMS-encrypted state bucket with S3-native locking, GitHub OIDC, plan/apply/agent/Bedrock roles.
- Reference module `s3-secure-bucket`; `envs/dev` and `envs/prod`.
- Workflows: validate → plan → sticky summary → Claude review on PRs; plan → approve → apply on main; nightly drift; `@claude`; guardrail tests. Fresh copies stay green until AWS is configured.
- Setup tooling: `scripts/setup.py` (init / backend / github), `scripts/doctor.sh`, `scripts/demo.sh`, `Makefile`.
- Tests: 63 command cases, 21 file cases, summarizer leak test.
