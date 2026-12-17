# Values come from `terraform -chdir=bootstrap output`. S3-native locking (no DynamoDB).
terraform {
  backend "s3" {
    bucket       = "CHANGE-ME-tfstate-bucket"
    key          = "envs/prod/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    kms_key_id   = "CHANGE-ME-state-kms-key-arn"
    use_lockfile = true
  }
}
