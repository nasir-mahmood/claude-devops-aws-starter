terraform {
  required_version = ">= 1.11.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Bootstrap starts with local state. After the first apply, migrate it into the bucket it
  # created: uncomment, fill in, then run `terraform init -migrate-state`.
  # backend "s3" {
  #   bucket       = "<state_bucket_name>"
  #   key          = "bootstrap/terraform.tfstate"
  #   region       = "<region>"
  #   encrypt      = true
  #   kms_key_id   = "<state_kms_key_arn>"
  #   use_lockfile = true
  # }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      ManagedBy  = "terraform"
      Repository = "${var.github_org}/${var.github_repo}"
      Component  = "bootstrap"
      Owner      = var.owner
    }
  }
}
