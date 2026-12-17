# Root module: compose modules, keep glue minimal.

module "artifacts_bucket" {
  source = "../../modules/s3-secure-bucket"

  name                               = "${var.name_prefix}-${var.environment}-artifacts-${var.account_id}"
  noncurrent_version_expiration_days = 365
  tags                               = { DataClassification = "internal" }
}

output "artifacts_bucket" {
  description = "Artifacts bucket name."
  value       = module.artifacts_bucket.id
}
