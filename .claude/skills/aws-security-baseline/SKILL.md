---
name: aws-security-baseline
description: AWS security requirements for every Terraform resource here (IAM, network, encryption, logging, per-service checklists mapped to AWS FSBP). Load when designing, writing or reviewing infra.
---

# AWS security baseline

Default stance: private, encrypted, least-privilege, logged. Deviations need a written
justification in the PR and an inline `#checkov:skip=<ID>:<reason>` on the resource.

## IAM
- No `"Action": "*"` and no `"Resource": "*"` for write actions. Read-only `"Resource": "*"`
  is acceptable only for List/Describe APIs that don't support resource-level permissions.
- Service trust policies include `aws:SourceAccount` and, where supported, `aws:SourceArn`.
- GitHub OIDC trust: `token.actions.githubusercontent.com:aud = sts.amazonaws.com` **and** a
  `sub` condition pinned to `repo:<org>/<repo>:environment:<env>` (apply) or a specific
  ref/pull_request (plan). Never `repo:<org>/*`.
- `iam:PassRole` always scoped to specific role ARNs + `iam:PassedToService`.
- Humans and workloads use roles; no IAM users with access keys (FSBP IAM.1-IAM.8).
- Prefer permissions boundaries for roles that can create other roles.

## Network
- No ingress from `0.0.0.0/0` / `::/0` except TCP 80/443 on public ALBs/NLBs/CloudFront (EC2.19, EC2.18).
- Default security group restricts all traffic (EC2.2). Use SG-to-SG references, not CIDRs, between tiers.
- Data stores and compute in private subnets; no public IPs on instances by default (EC2.9).
- VPC flow logs enabled (EC2.6). Gateway endpoints for S3/DynamoDB; interface endpoints for
  ECR, STS, Secrets Manager, SSM, Logs in private-only VPCs.
- IMDSv2 required on EC2/launch templates (`http_tokens = "required"`) (EC2.8).

## Encryption & keys
- At rest everywhere: S3 (SSE-KMS for sensitive data, bucket key on), EBS default encryption,
  RDS/Aurora `storage_encrypted`, DynamoDB SSE, SQS/SNS KMS, CloudWatch Logs KMS for sensitive logs.
- Customer-managed KMS keys: `enable_key_rotation = true`, `deletion_window_in_days >= 14`,
  key policy grants admin to the account root/admin role, usage to specific principals.
- In transit: TLS-only bucket policies (`aws:SecureTransport = false` → Deny) (S3.5),
  ALB listeners HTTPS with a modern TLS policy, RDS `rds.force_ssl`.

## Secrets
- Never in code, tfvars, outputs or plain env vars. RDS: `manage_master_user_password = true`.
  Apps: Secrets Manager/SSM SecureString referenced by ARN (ECS `secrets`, Lambda extension).
- Outputs that could carry secrets are `sensitive = true`.

## Logging & detection
- CloudTrail multi-region with log file validation, S3 + KMS (CloudTrail.1/2/4).
- AWS Config, GuardDuty, Security Hub (FSBP standard) enabled per account/region.
- CloudWatch log groups: `retention_in_days` set (default 90 dev / 365 prod).
- S3 server access logs or CloudTrail data events for sensitive buckets; ALB access logs.

## Per-service quick checklist
| Service | Must have |
|---|---|
| S3 | public access block (all 4 true), ownership `BucketOwnerEnforced`, SSE, versioning for data, TLS-only policy, lifecycle incl. noncurrent expiry |
| RDS/Aurora | private subnets, encrypted, deletion protection, backups ≥ 7d, IAM auth or managed password, auto minor upgrades, Performance Insights encrypted |
| DynamoDB | PITR on, SSE (CMK for sensitive), deletion protection |
| EKS | private endpoint (or public with CIDR allowlist), secrets envelope encryption, control-plane logging, IRSA/Pod Identity, managed node groups with IMDSv2 |
| Lambda | least-privilege role, no secrets in env, reserved concurrency where needed, X-Ray/logs retention, VPC only if needed |
| ALB | HTTPS + redirect 80→443, `drop_invalid_header_fields = true`, access logs, WAF for internet-facing |
| ECR | scan on push, immutable tags, lifecycle policy, KMS |
| SQS/SNS | KMS, TLS-only policy, DLQ for SQS |

## Red flags that always block
Public S3 bucket or object ACL · `0.0.0.0/0` on 22/3389/DB ports · `Principal: "*"` in a trust
or resource policy without strict conditions · KMS key policy `kms:*` to non-root · disabled
CloudTrail/flow logs · plaintext secret anywhere.
