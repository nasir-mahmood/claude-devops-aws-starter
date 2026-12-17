# s3-secure-bucket

Private, encrypted S3 bucket with the repo's security baseline built in. Use it as the
template for how modules in this repo are written.

## What you get
| Control | How |
|---|---|
| No public access | Public access block (all four), `BucketOwnerEnforced` (ACLs disabled) |
| Encryption at rest | SSE-KMS with bucket keys; dedicated rotating CMK unless `kms_key_arn` is passed |
| Encryption in transit | Bucket policy denies non-TLS and TLS < 1.2 |
| Recoverability | Versioning on, noncurrent expiry, `prevent_destroy` |
| Hygiene | Abort incomplete multipart uploads after 7 days |
| Audit | Optional server access logging (`access_logging`) |

## Usage
```hcl
module "artifacts" {
  source = "../../modules/s3-secure-bucket"
  name   = "acme-dev-artifacts-123456789012"
  tags   = { DataClassification = "internal" }
}
```

## Inputs
| Name | Type | Default | Description |
|---|---|---|---|
| `name` | string | — | Bucket name |
| `kms_key_arn` | string | `null` | Existing CMK; null creates one |
| `enable_versioning` | bool | `true` | Object versioning |
| `noncurrent_version_expiration_days` | number | `90` | Expire old versions |
| `access_logging` | object | `null` | `{ target_bucket, target_prefix }` |
| `force_destroy` | bool | `false` | Allow deleting non-empty bucket |
| `tags` | map(string) | `{}` | Extra tags |

## Outputs
`id`, `arn`, `kms_key_arn`

## Notes
- `prevent_destroy` is intentional. Removing a bucket = a deliberate, reviewed PR that
  first removes the lifecycle guard.
- Checkov skips (replication, event notifications, access logging) are inline with reasons.
