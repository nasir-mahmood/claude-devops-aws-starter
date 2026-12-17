# Customising

## Add an environment (e.g. staging)
1. `cp -r envs/dev envs/staging`, change `key` in `backend.tf` to `envs/staging/terraform.tfstate`,
   set `environment = "staging"` in `terraform.tfvars`.
2. Add `staging = {}` to `environments` in `bootstrap/terraform.tfvars` and re-apply bootstrap.
3. Add `staging` to the matrices in `.github/workflows/terraform.yml` and `drift-detection.yml`
   (order matters for apply: `[dev, staging, prod]`).
4. `python3 scripts/setup.py github --apply` to create the environment + variable.

## Multi-account (recommended for prod)
- Run `bootstrap/` once per account (separate state buckets, separate roles).
- Point each `envs/<env>/backend.tf` at its account's bucket and set `account_id` per env.
- Plan roles differ per account: replace `vars.AWS_PLAN_ROLE_ARN` with a matrix `include:` map,
  e.g. `include: [{env: dev, plan_role: arn:...}, {env: prod, plan_role: arn:...}]`, and use
  `${{ matrix.plan_role }}`.
- Give `claude-readonly` only in the dev account, or keep the prod one plan-free.

## Tighten apply roles
`environments = { prod = { policy_arns = ["arn:aws:iam::<acct>:policy/InfraDeploy"], permissions_boundary_arn = "..." } }`.
Start from `AdministratorAccess` in a sandbox, use IAM Access Analyzer policy generation from
CloudTrail to produce a scoped policy, then switch.

## Add checks
Anything added to `scripts/validate.sh` automatically runs locally, inside Claude's loop and in CI:
- `infracost breakdown --path envs/dev`
- `trivy config .`
- `conftest test --policy policy/ <plan.json>` for OPA rules

## Add your own guardrails
1. Add a rule to `.claude/hooks/guard-bash.py` (or `protect-files.py`).
2. Add test cases to `tests/test_guard_bash.py` (both the blocked and the still-allowed variants).
3. `make test`. CI's `guardrails` workflow runs the same tests.

## Add agents and skills
- Agents: `.claude/agents/<name>.md` with `name`, `description` (when to use), `tools`, `model`.
  Keep tools minimal; reviewers should not get `Write`/`Edit`.
- Skills: `.claude/skills/<name>/SKILL.md`; description ≤ 200 chars if you also want to upload it
  to claude.ai. Put long reference material in extra files the skill links to.

## Share across many repos (plugin)
Package `.claude/agents`, `.claude/skills` and `.claude/hooks` as a Claude Code plugin in an internal
marketplace repo (`.claude-plugin/plugin.json` + `marketplace.json`). Every infra repo then gets the
same guardrails with `/plugin install`, and updates flow from one place.

## Other CI systems
- **GitLab CI:** reuse `scripts/validate.sh` and the summarizer; run Claude with `claude -p` headless,
  `--allowedTools` and `--max-turns`.
- **Atlantis / Terraform Cloud:** keep the Claude Code layer (`.claude/`, `CLAUDE.md`) and the bootstrap
  agent role; drop the apply job and feed their plan JSON to the summarizer.
