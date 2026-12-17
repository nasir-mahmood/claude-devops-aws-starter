variable "environment" {
  description = "Environment name; must match the directory and GitHub environment."
  type        = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging or prod."
  }
}

variable "account_id" {
  description = "AWS account ID for this environment."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "region" {
  description = "AWS region."
  type        = string
}

variable "owner" {
  description = "Owning team (tag)."
  type        = string
}

variable "cost_center" {
  description = "Cost allocation tag."
  type        = string
}

variable "repository" {
  description = "org/repo of this infra repository (tag)."
  type        = string
}

variable "name_prefix" {
  description = "Prefix for globally-unique names, e.g. your org slug."
  type        = string
}
