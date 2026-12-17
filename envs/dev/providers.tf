provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id] # refuse to run against the wrong account

  default_tags {
    tags = {
      Environment = var.environment
      Owner       = var.owner
      CostCenter  = var.cost_center
      ManagedBy   = "terraform"
      Repository  = var.repository
    }
  }
}
