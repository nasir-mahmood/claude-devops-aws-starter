variable "account_id" {
  description = "AWS account ID this bootstrap targets (guards against applying to the wrong account)."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be a 12-digit AWS account ID."
  }
}

variable "region" {
  description = "Primary AWS region for the state bucket and roles' default region."
  type        = string
  default     = "us-east-1"
}

variable "owner" {
  description = "Owning team, used in tags."
  type        = string
  default     = "platform"
}

variable "github_org" {
  description = "GitHub organisation or user that owns the infra repository."
  type        = string
}

variable "github_repo" {
  description = "Infra repository name (without the org)."
  type        = string
}

variable "default_branch" {
  description = "Branch whose pushes run plan/apply."
  type        = string
  default     = "main"
}

variable "state_bucket_name" {
  description = "Globally unique name for the Terraform state bucket."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.state_bucket_name))
    error_message = "Must be a valid S3 bucket name."
  }
}

variable "create_github_oidc_provider" {
  description = "Create the GitHub Actions OIDC provider. Set false if the account already has one."
  type        = bool
  default     = true
}

variable "environments" {
  description = <<-EOT
    Environments that get an apply role. Key = GitHub environment name (must match envs/<key>).
    policy_arns: managed policies for the apply role. AdministratorAccess is the pragmatic default
    for a dedicated infra pipeline; tighten per account, and consider a permissions boundary.
  EOT
  type = map(object({
    policy_arns              = optional(list(string), ["arn:aws:iam::aws:policy/AdministratorAccess"])
    permissions_boundary_arn = optional(string)
  }))
  default = {
    dev  = {}
    prod = {}
  }
}

variable "agent_trusted_principal_arns" {
  description = <<-EOT
    IAM principals (typically your IAM Identity Center permission-set role ARNs) allowed to assume
    the claude-readonly agent role. Empty = any principal in this account that has
    sts:AssumeRole permission for it.
  EOT
  type        = list(string)
  default     = []
}

variable "agent_dev_state_prefix" {
  description = "State key prefix the agent role may read for local dev plans."
  type        = string
  default     = "envs/dev/"
}

variable "enable_bedrock_role" {
  description = "Create a role that lets the Claude GitHub Action call Amazon Bedrock via OIDC (no API key)."
  type        = bool
  default     = false
}
