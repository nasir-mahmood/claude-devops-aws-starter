################################################################################
# claude-readonly: the role Claude Code uses on your laptop (AWS_PROFILE=claude-readonly).
#
# This is the REAL security boundary. Hooks and deny rules are guardrails; IAM is enforcement.
#   + ReadOnlyAccess (describe/list/get metadata, logs, metrics)
#   + read dev state + write dev lock files (local dev plans)
#   - explicit DENY on secret values, KMS decrypt (except state via S3), object data outside
#     dev state (so it can never read prod state), and common data-plane reads.
################################################################################

locals {
  agent_principals = length(var.agent_trusted_principal_arns) > 0 ? var.agent_trusted_principal_arns : ["arn:aws:iam::${var.account_id}:root"]
}

data "aws_iam_policy_document" "agent_trust" {
  statement {
    actions = ["sts:AssumeRole", "sts:SetSourceIdentity", "sts:TagSession"]
    principals {
      type        = "AWS"
      identifiers = local.agent_principals
    }
  }
}

resource "aws_iam_role" "agent" {
  name                 = "claude-readonly"
  description          = "Read-only role for AI coding agents (Claude Code) working on ${local.repo}"
  assume_role_policy   = data.aws_iam_policy_document.agent_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "agent_readonly" {
  role       = aws_iam_role.agent.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

data "aws_iam_policy_document" "agent" {
  # ---- allow: local dev plans ----
  statement {
    sid       = "ListStateBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "ReadDevState"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/${var.agent_dev_state_prefix}*"]
  }
  statement {
    sid       = "DevLockFiles"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/${var.agent_dev_state_prefix}*.tflock"]
  }
  statement {
    sid       = "StateKeyViaS3Only"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.state.arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.${var.region}.amazonaws.com"]
    }
  }

  # ---- deny: secrets & data ----
  statement {
    sid    = "DenySecretValues"
    effect = "Deny"
    actions = [
      "secretsmanager:GetSecretValue", "secretsmanager:BatchGetSecretValue",
      "ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath", "ssm:GetParameterHistory",
      "ssm:StartSession", "ssm:SendCommand",
      "ec2:GetPasswordData", "lambda:GetFunction", "rds:GenerateDbAuthToken",
      "ecr:GetAuthorizationToken", "codeartifact:GetAuthorizationToken",
      "iam:CreateAccessKey", "sts:GetSessionToken", "sts:GetFederationToken",
    ]
    resources = ["*"]
  }
  statement {
    sid           = "DenyKmsDecryptExceptState"
    effect        = "Deny"
    actions       = ["kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
    not_resources = [aws_kms_key.state.arn]
  }
  statement {
    sid           = "DenyObjectDataExceptDevState"
    effect        = "Deny"
    actions       = ["s3:GetObject", "s3:GetObjectVersion", "s3:GetObjectTorrent"]
    not_resources = ["${aws_s3_bucket.state.arn}/${var.agent_dev_state_prefix}*"]
  }
  statement {
    sid    = "DenyDataPlaneReads"
    effect = "Deny"
    actions = [
      "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:Scan",
      "dynamodb:ExportTableToPointInTime", "rds-data:*", "athena:GetQueryResults",
      "sqs:ReceiveMessage", "kinesis:GetRecords", "glue:GetTable*",
      "s3:SelectObjectContent", "redshift-data:GetStatementResult",
      "cloudformation:GetTemplate",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "agent" {
  name   = "agent-guardrails"
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.agent.json
}
