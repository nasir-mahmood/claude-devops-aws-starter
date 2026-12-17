#!/usr/bin/env bash
# shellcheck disable=SC2015
# Checks your machine and this repo copy are ready. Safe to run any time: read-only.
#   ./scripts/doctor.sh
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

ok=0; warn=0; bad=0
g(){ printf '  \033[32m✔\033[0m %-22s %s\n' "$1" "$2"; ok=$((ok+1)); }
w(){ printf '  \033[33m!\033[0m %-22s %s\n' "$1" "$2"; warn=$((warn+1)); }
b(){ printf '  \033[31m✘\033[0m %-22s %s\n' "$1" "$2"; bad=$((bad+1)); }
ver(){ "$@" 2>/dev/null | head -1; }

# version_ge 1.17.3 1.11.0
version_ge(){ [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]; }

echo; echo "== Required"
command -v git >/dev/null && g git "$(ver git --version)" || b git "install git"
if command -v python3 >/dev/null; then
  pv=$(python3 -c 'import sys;print("%d.%d.%d"%sys.version_info[:3])')
  version_ge "$pv" 3.9.0 && g python3 "$pv" || b python3 "$pv (need >= 3.9; hooks are Python)"
else b python3 "install Python 3.9+ (hooks need it)"; fi
if command -v terraform >/dev/null; then
  tv=$(terraform version -json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["terraform_version"])' 2>/dev/null || echo 0)
  version_ge "$tv" 1.11.0 && g terraform "$tv" || b terraform "$tv (need >= 1.11 for S3-native locking)"
else b terraform "https://developer.hashicorp.com/terraform/install"; fi
if command -v aws >/dev/null; then
  av=$(aws --version 2>&1 | awk '{print $1}'); [[ "$av" == aws-cli/2* ]] && g "aws cli" "$av" || w "aws cli" "$av (v2 recommended)"
else b "aws cli" "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"; fi
command -v claude >/dev/null && g "claude code" "$(ver claude --version)" || b "claude code" "https://docs.claude.com/en/docs/claude-code/overview"

echo; echo "== Recommended"
command -v tflint >/dev/null   && g tflint "$(ver tflint --version)"     || w tflint "https://github.com/terraform-linters/tflint (validate.sh skips it)"
command -v checkov >/dev/null  && g checkov "$(ver checkov --version)"   || w checkov "pipx install checkov (validate.sh skips it)"
command -v gitleaks >/dev/null && g gitleaks "$(ver gitleaks version)"   || w gitleaks "https://github.com/gitleaks/gitleaks"
command -v gh >/dev/null       && g "gh (GitHub CLI)" "$(ver gh --version)" || w "gh (GitHub CLI)" "needed for: scripts/setup.py github --apply"
command -v uvx >/dev/null      && g "uv / uvx" "$(ver uv --version)"     || w "uv / uvx" "needed by the AWS MCP server: https://docs.astral.sh/uv/"
command -v docker >/dev/null   && g docker "$(ver docker --version)"     || w docker "needed by the Terraform MCP server"
command -v pre-commit >/dev/null && g pre-commit "$(ver pre-commit --version)" || w pre-commit "pipx install pre-commit && pre-commit install"
if [[ "$(uname -s)" == "Linux" ]]; then
  { command -v bwrap >/dev/null && command -v socat >/dev/null; } && g "sandbox deps" "bubblewrap + socat" \
    || w "sandbox deps" "sudo apt-get install bubblewrap socat (else Bash sandbox is off)"
fi

echo; echo "== This repository"
for f in .claude/hooks/*.py scripts/validate.sh tests/run_all.sh; do
  [[ -x "$f" ]] || { w "executable bits" "chmod +x .claude/hooks/*.py scripts/*.sh tests/*.sh"; break; }
done
[[ -f .claude/settings.local.json ]] && g "settings.local.json" "present" \
  || w "settings.local.json" "run: python3 scripts/setup.py init  (sets AWS_PROFILE=claude-readonly)"
if grep -q "\[profile claude-readonly\]" "${AWS_CONFIG_FILE:-$HOME/.aws/config}" 2>/dev/null; then
  g "aws profile" "claude-readonly configured"
else
  w "aws profile" "add [profile claude-readonly] (terraform -chdir=bootstrap output aws_config_snippet)"
fi
if grep -rqs "CHANGE-ME" envs/*/backend.tf; then w "backend.tf" "placeholders left: python3 scripts/setup.py backend"; else g "backend.tf" "configured"; fi
if grep -qs '"111111111111"' envs/dev/terraform.tfvars; then w "terraform.tfvars" "placeholders left: python3 scripts/setup.py init"; else g "terraform.tfvars" "configured"; fi
if grep -q "nasir-mahmood/claude-devops-aws-starter" <<<"$(git remote get-url origin 2>/dev/null)"; then
  w "git remote" "still pointing at the upstream template; create your own (private) repo"
fi
python3 -m json.tool .claude/settings.json >/dev/null 2>&1 && g "settings.json" "valid JSON" || b "settings.json" "invalid JSON"

echo
printf '%d ok, %d warnings, %d missing\n' "$ok" "$warn" "$bad"
[[ $bad -eq 0 ]]
