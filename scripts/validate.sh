#!/usr/bin/env bash
# Single source of truth for "is this Terraform OK". Used by humans, Claude and CI.
#
#   ./scripts/validate.sh                      # all Terraform dirs
#   ./scripts/validate.sh modules/x envs/dev   # specific dirs
#
# Env:
#   STRICT=1   missing terraform/tflint/checkov is an error (CI sets this)
#   SKIP_INIT=1  skip `terraform init -backend=false` (faster when already initialised)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
STRICT="${STRICT:-0}"
export TF_IN_AUTOMATION=1 TF_INPUT=0
export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-$HOME/.terraform.d/plugin-cache}"
mkdir -p "$TF_PLUGIN_CACHE_DIR"

red()   { printf '\033[31m%s\033[0m\n' "$*"; }
green() { printf '\033[32m%s\033[0m\n' "$*"; }
yellow(){ printf '\033[33m%s\033[0m\n' "$*"; }
step()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }

FAILED=()
fail() { FAILED+=("$1"); red "FAIL: $1"; }

have() {
  if command -v "$1" >/dev/null 2>&1; then return 0; fi
  if [[ "$STRICT" == "1" && "$2" == "required" ]]; then fail "$1 not installed"; else yellow "skip: $1 not installed"; fi
  return 1
}

# ---------------------------------------------------------------- targets
if [[ $# -gt 0 ]]; then
  DIRS=("$@")
else
  mapfile -t DIRS < <(find bootstrap modules envs -name '*.tf' -not -path '*/.terraform/*' -exec dirname {} \; 2>/dev/null | sort -u)
fi
[[ ${#DIRS[@]} -eq 0 ]] && { yellow "No Terraform directories found."; exit 0; }
echo "Targets: ${DIRS[*]}"

# ---------------------------------------------------------------- terraform fmt + validate
if have terraform required; then
  step "terraform fmt"
  if ! terraform fmt -check -recursive -diff "${DIRS[@]}"; then
    fail "terraform fmt (run: terraform fmt -recursive)"
  fi

  step "terraform validate"
  for d in "${DIRS[@]}"; do
    if [[ "${SKIP_INIT:-0}" != "1" ]]; then
      if ! out=$(terraform -chdir="$d" init -backend=false -input=false -no-color 2>&1); then
        echo "$out" | tail -20; fail "terraform init ($d)"; continue
      fi
    fi
    if out=$(terraform -chdir="$d" validate -no-color 2>&1); then
      green "ok  $d"
    else
      echo "$out"; fail "terraform validate ($d)"
    fi
  done
fi

# ---------------------------------------------------------------- tflint
if have tflint required; then
  step "tflint"
  tflint --init --config="$ROOT/.tflint.hcl" >/dev/null 2>&1 || yellow "tflint --init failed (offline?); continuing"
  for d in "${DIRS[@]}"; do
    if tflint --chdir="$d" --config="$ROOT/.tflint.hcl" --format=compact --no-color; then
      green "ok  $d"
    else
      fail "tflint ($d)"
    fi
  done
fi

# ---------------------------------------------------------------- checkov
if have checkov required; then
  step "checkov"
  args=()
  for d in "${DIRS[@]}"; do args+=(-d "$d"); done
  if ! checkov --config-file "$ROOT/.checkov.yaml" "${args[@]}"; then
    fail "checkov"
  fi
fi

# ---------------------------------------------------------------- secrets
if have gitleaks optional; then
  step "gitleaks"
  if ! gitleaks detect --no-banner --redact --source "$ROOT" >/dev/null 2>&1; then
    gitleaks detect --no-banner --redact --source "$ROOT" 2>&1 | tail -30
    fail "gitleaks (possible secret committed)"
  else
    green "ok  no secrets found"
  fi
fi

# ---------------------------------------------------------------- summary
echo
if [[ ${#FAILED[@]} -gt 0 ]]; then
  red "validate.sh: ${#FAILED[@]} check(s) failed:"
  printf '  - %s\n' "${FAILED[@]}"
  exit 1
fi
green "validate.sh: all checks passed"
