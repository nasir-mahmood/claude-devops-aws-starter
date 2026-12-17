# Contributing

Thanks for helping make AI-assisted infrastructure safer. Issues and PRs are welcome.

## Ground rules
1. **Keep the model intact:** the agent is read-only; only CI applies, behind human approval.
   PRs that give the agent write credentials or weaken a deny will be declined.
2. **Every guardrail change needs a test.** Add cases to `tests/test_guard_bash.py`,
   `tests/test_protect_files.py` or `tests/test_summarizer.py`.
3. **No real secrets, even fake-looking ones, as literals.** Build test secrets at runtime
   (see `tests/fixtures.py`) so secret scanners stay quiet.
4. **Stdlib only** for hooks and scripts (they run on every engineer's machine).

## Dev loop
```bash
make test        # hooks + summarizer regression tests (no AWS needed)
make demo        # see the guardrails in action
make validate    # terraform fmt/validate, tflint, checkov, gitleaks
actionlint .github/workflows/*.yml   # if you touch workflows
```

## Good first contributions
- New guard rules (e.g. `eksctl delete`, `aws cloudformation delete-stack` variants) + tests
- Extra summarizer risk checks (RDS parameter groups, EKS public endpoints, WAF removal)
- Modules that follow `tf-module-standards` (VPC baseline, ECR, KMS)
- Multi-account variant of `bootstrap/`
- Docs for GitLab CI / Atlantis / Terraform Cloud users

## Commit style
Conventional commits: `feat(guard): block eksctl delete cluster`, `fix(summarizer): ...`, `docs: ...`.
