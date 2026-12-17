output "state_bucket" {
  description = "Terraform state bucket name (use in envs/*/backend.tf)."
  value       = aws_s3_bucket.state.id
}

output "state_kms_key_arn" {
  description = "KMS key encrypting state (use as kms_key_id in backend config)."
  value       = aws_kms_key.state.arn
}

output "github_variables" {
  description = "Set these as GitHub Actions variables (Settings -> Secrets and variables -> Actions -> Variables)."
  value = merge(
    {
      "repo: AWS_REGION"        = var.region
      "repo: AWS_PLAN_ROLE_ARN" = aws_iam_role.plan.arn
    },
    { for env, r in aws_iam_role.apply : "environment ${env}: AWS_APPLY_ROLE_ARN" => r.arn },
    var.enable_bedrock_role ? { "repo: CLAUDE_BEDROCK_ROLE_ARN" = aws_iam_role.bedrock[0].arn, "repo: CLAUDE_USE_BEDROCK" = "true" } : {}
  )
}

output "agent_role_arn" {
  description = "Role for Claude Code on developer machines."
  value       = aws_iam_role.agent.arn
}

output "aws_config_snippet" {
  description = "Append to ~/.aws/config. Replace source_profile with your SSO/admin profile."
  value       = <<-EOT
    [profile claude-readonly]
    role_arn       = ${aws_iam_role.agent.arn}
    source_profile = <your-sso-profile>
    role_session_name = claude-code
    region         = ${var.region}
    duration_seconds = 3600
  EOT
}
