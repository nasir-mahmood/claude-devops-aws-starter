.PHONY: help doctor setup demo test validate fmt lock
.DEFAULT_GOAL := help

help: ## Show targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  \033[36m%-10s\033[0m %s\n",$$1,$$2}'

doctor: ## Check prerequisites and setup state (read-only)
	@./scripts/doctor.sh

setup: ## Personalise this copy (interactive)
	@python3 scripts/setup.py init

demo: ## 2-minute guardrails demo, no AWS needed
	@./scripts/demo.sh

test: ## Regression tests for hooks + plan summarizer
	@./tests/run_all.sh

validate: ## fmt, validate, tflint, checkov, gitleaks on all Terraform
	@./scripts/validate.sh

fmt: ## terraform fmt everything
	@terraform fmt -recursive bootstrap modules envs

lock: ## Generate provider lock files for linux + macOS
	@for e in envs/dev envs/prod bootstrap; do terraform -chdir=$$e init -backend=false -input=false >/dev/null && terraform -chdir=$$e providers lock -platform=linux_amd64 -platform=linux_arm64 -platform=darwin_arm64 -platform=darwin_amd64; done
