# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| CI shows only `validate`; plan/apply skipped with "AWS not configured" | `AWS_PLAN_ROLE_ARN` repo variable not set | Step 7 of [setup](setup.md#7-configure-github) |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | OIDC `sub` mismatch (repo renamed, other branch, env name differs) | Check `github_org`/`github_repo` in bootstrap tfvars; apply jobs must run in environment `dev`/`prod`; re-apply bootstrap |
| `Error acquiring the state lock` | Another plan/apply running, or a crashed run left a `.tflock` | Wait; if stale, a human removes `envs/<env>/terraform.tfstate.tflock` from the bucket |
| `Saved plan is stale` in apply | State changed between plan and apply | Re-run the workflow (it re-plans); this is a safety feature |
| Apply job says "No changes planned" | The plan had no diff for that env (no artifact) | Expected |
| Claude review job doesn't run | `CLAUDE_ENABLED` not `true`, PR from a fork, or no auth secret | [Claude in CI](setup.md#claude) |
| Claude review fails with auth error | Wrong secret name, or Bedrock model not enabled / wrong `CLAUDE_MODEL` | Test the key locally with `claude`; for Bedrock use an inference-profile ID with access in that region group |
| Every command in Claude Code is "denied: guard error" | Hook crashed (fail-closed), often Python < 3.9 or not on PATH | `python3 --version`; run `echo '{"tool_input":{"command":"ls"}}' \| .claude/hooks/guard-bash.py` |
| Hooks don't run at all | Not executable, or workspace not trusted | `chmod +x .claude/hooks/*.py`; restart Claude Code and accept trust; check `/hooks` |
| Legit command blocked | Rule too broad | Run it yourself, then open an issue with the exact command; add a test + fix |
| `terraform plan` in Claude: AccessDenied on state | Running in `envs/prod`, or profile isn't `claude-readonly`, or dev prefix differs | Local plans are dev-only by design; check `.claude/settings.local.json` and `agent_dev_state_prefix` |
| MCP server `aws-mcp` fails to start | `uv` missing, or profile `claude-readonly` not in `~/.aws/config` | Install uv; add the profile; `/mcp` → restart |
| MCP server `terraform` fails to start | Docker not running | Start Docker, or remove it from `.mcp.json` |
| `/sandbox` shows only Dependencies tab | bubblewrap/socat missing (Linux) | `sudo apt-get install bubblewrap socat`; on Ubuntu see AppArmor note in the Claude Code docs |
| tflint: `plugin "aws" not found` | Plugins not initialised | `tflint --init` (needs GitHub access) |
| Push blocked by secret scanning | A real or realistic-looking secret in a commit | Remove it from history; never commit secrets — tests build fake ones at runtime |
| `pre-commit` slow on first run | Downloads hook environments | One-time; subsequent runs are cached |

Still stuck? Open an issue with `./scripts/doctor.sh` output (redacted).
