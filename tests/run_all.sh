#!/usr/bin/env bash
# Regression tests for the Claude Code guardrails. Run after any change to .claude/hooks or the summarizer.
set -euo pipefail
cd "$(dirname "$0")"
python3 test_guard_bash.py | tail -1
python3 test_protect_files.py | tail -1
python3 test_summarizer.py
