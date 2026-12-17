################################################################################
# GitHub Actions OIDC: short-lived credentials, no stored AWS keys.
#
#   plan role   <- pull_request + pushes to main   (ReadOnlyAccess + state read + lock files)
#   apply roles <- environment:<env> only          (one per env; prod gated by reviewers)
#   bedrock     <- this repo (optional)            (invoke Claude models only)
################################################################################

locals {
  repo       = "${var.github_org}/${var.github_repo}"
  oidc_host  = "token.actions.githubusercontent.com"
  oidc_arn   = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
  state_objs = "${aws_s3_bucket.state.arn}/*"
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_github_oidc_provider ? 1 : 0
  url            = "https://${local.oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1
  url   = "https://${local.oidc_host}"
}

# ------------------------------------------------------------------ plan role
data "aws_iam_policy_document" "plan_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:sub"
      values = [
        "repo:${local.repo}:pull_request",
        "repo:${local.repo}:ref:refs/heads/${var.default_branch}",
      ]
    }
  }
}

resource "aws_iam_role" "plan" {
  name                 = "gha-terraform-plan"
  description          = "GitHub Actions terraform plan for ${local.repo} (read-only)"
  assume_role_policy   = data.aws_iam_policy_document.plan_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "plan_readonly" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

data "aws_iam_policy_document" "plan_state" {
  statement {
    sid       = "ListStateBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "ReadState"
    actions   = ["s3:GetObject"]
    resources = [local.state_objs]
  }
  statement {
    sid       = "LockFilesOnly"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/*.tflock"]
  }
  statement {
    sid       = "StateKey"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.state.arn]
  }
}

resource "aws_iam_role_policy" "plan_state" {
  name   = "terraform-state-read-and-lock"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.plan_state.json
}

# ------------------------------------------------------------------ apply roles
data "aws_iam_policy_document" "apply_trust" {
  for_each = var.environments
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:sub"
      values   = ["repo:${local.repo}:environment:${each.key}"]
    }
  }
}

resource "aws_iam_role" "apply" {
  for_each             = var.environments
  name                 = "gha-terraform-apply-${each.key}"
  description          = "GitHub Actions terraform apply for ${local.repo} environment ${each.key}"
  assume_role_policy   = data.aws_iam_policy_document.apply_trust[each.key].json
  permissions_boundary = each.value.permissions_boundary_arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "apply" {
  #checkov:skip=CKV_AWS_274:Apply roles for a dedicated IaC pipeline; scope via var.environments policy_arns / permissions boundary.
  for_each = {
    for pair in flatten([
      for env, cfg in var.environments : [for arn in cfg.policy_arns : { key = "${env}|${arn}", env = env, arn = arn }]
    ]) : pair.key => pair
  }
  role       = aws_iam_role.apply[each.value.env].name
  policy_arn = each.value.arn
}

data "aws_iam_policy_document" "apply_state" {
  for_each = var.environments
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/envs/${each.key}/*"]
  }
  statement {
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.state.arn]
  }
}

resource "aws_iam_role_policy" "apply_state" {
  for_each = var.environments
  name     = "terraform-state-${each.key}"
  role     = aws_iam_role.apply[each.key].id
  policy   = data.aws_iam_policy_document.apply_state[each.key].json
}

# ------------------------------------------------------------------ Bedrock (optional)
data "aws_iam_policy_document" "bedrock_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "${local.oidc_host}:sub"
      values   = ["repo:${local.repo}:*"]
    }
  }
}

data "aws_iam_policy_document" "bedrock_invoke" {
  #checkov:skip=CKV_AWS_356:ListInferenceProfiles and aws-marketplace subscription actions do not support resource-level permissions.
  statement {
    sid     = "InvokeClaude"
    actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:GetInferenceProfile"]
    resources = [
      "arn:aws:bedrock:*::foundation-model/anthropic.*",
      "arn:aws:bedrock:*:${var.account_id}:inference-profile/*",
    ]
  }
  statement {
    sid       = "ListInferenceProfiles"
    actions   = ["bedrock:ListInferenceProfiles"]
    resources = ["*"]
  }
  statement {
    # Per the Claude Code Bedrock IAM guidance; can be removed once model access is enabled.
    sid       = "MarketplaceModelAccess"
    actions   = ["aws-marketplace:ViewSubscriptions", "aws-marketplace:Subscribe"]
    resources = ["*"]
  }
}

resource "aws_iam_role" "bedrock" {
  count                = var.enable_bedrock_role ? 1 : 0
  name                 = "gha-claude-bedrock"
  description          = "Claude Code GitHub Action -> Amazon Bedrock for ${local.repo}"
  assume_role_policy   = data.aws_iam_policy_document.bedrock_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "bedrock" {
  count  = var.enable_bedrock_role ? 1 : 0
  name   = "bedrock-invoke-claude"
  role   = aws_iam_role.bedrock[0].id
  policy = data.aws_iam_policy_document.bedrock_invoke.json
}
