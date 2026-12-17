---
name: tf-module-standards
description: House conventions for writing Terraform modules and env root modules in this repo (layout, versions, variables, tagging, lifecycle, refactors). Load before writing or reviewing any .tf file.
---

# Terraform module standards

## Layout
```
modules/<name>/            envs/<env>/
  main.tf                    backend.tf      # S3 backend, use_lockfile = true
  variables.tf               providers.tf    # provider + default_tags + allowed_account_ids
  outputs.tf                 versions.tf
  versions.tf                main.tf         # module calls only, minimal glue
  README.md                  variables.tf
  examples/basic/main.tf     terraform.tfvars  # non-secret values only
```
- Module names: `kebab-case`, describe the capability (`s3-secure-bucket`, `vpc-baseline`).
- Resource names inside modules: `this` for the primary resource, descriptive otherwise.
- One state per env root. Never share state between dev and prod.

## Versions
- `required_version = ">= 1.11.0"` (S3-native state locking is GA from 1.11).
- Modules: provider constraint as a floor, e.g. `aws = { source = "hashicorp/aws", version = ">= 6.0" }`.
- Env roots: pessimistic pin `~> 6.x` and commit `.terraform.lock.hcl`
  (generate for all CI/dev platforms: `terraform providers lock -platform=linux_amd64 -platform=darwin_arm64`).
- Modules **never** contain `provider` or `backend` blocks.

## Variables & outputs
- Every variable: `description`, `type`; `validation` where a bad value is plausible
  (names, CIDRs, enums, retention days). Avoid `type = any`.
- Optional complex inputs: `object({...})` with `optional()` attributes and defaults.
- Sensitive inputs/outputs: `sensitive = true`. Prefer outputting ARNs/IDs, never secrets.
- Booleans are positive (`enable_versioning`, not `disable_versioning`).

## Tagging
- Tags come from the provider's `default_tags` in each env: `Environment`, `Owner`,
  `CostCenter`, `ManagedBy = "terraform"`, `Repository`.
- Modules accept `tags = map(string)` for resource-specific extras and merge them.

## Resource patterns
- `for_each` over maps/sets of strings, not `count`, for anything with identity.
  `count` only for on/off toggles (`count = var.enabled ? 1 : 0`).
- Use `aws_iam_policy_document` data sources, not inline JSON strings.
- Stateful resources (RDS, DynamoDB, S3 with data, EFS, KMS, EBS): deletion protection
  and/or `lifecycle { prevent_destroy = true }`; snapshots/backups on.
- Renames and refactors: `moved { from = ... to = ... }`. Imports: `import {}` blocks in
  code, reviewed in a PR — never the CLI.
- No `local-exec`/`remote-exec` provisioners unless there is no alternative (justify in PR).
- No `depends_on` unless there is a hidden dependency Terraform cannot see (comment why).
- Data sources must not be used to look up things the same state creates.

## Docs
- README: purpose, usage example, inputs, outputs, security notes.
  If `terraform-docs` is installed: `terraform-docs markdown table --output-file README.md --output-mode inject .`

## Before declaring done
`./scripts/validate.sh modules/<name> envs/dev` → zero errors, no HIGH/CRITICAL checkov
findings without an inline, justified skip.
