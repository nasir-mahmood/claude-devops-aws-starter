"""The redacting plan summarizer must catch every risk and leak none of the planted secrets."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtures import make_plans  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
S = str(ROOT / ".claude/skills/terraform-plan-review/scripts/summarize_plan.py")

tmp = tempfile.mkdtemp()
SECRETS = make_plans(tmp)
os.chdir(tmp)

r = subprocess.run([sys.executable, S, "plan.json", "--label", "dev"], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
md = r.stdout
rj = subprocess.run([sys.executable, S, "plan.json", "--format", "json"], capture_output=True, text=True)
everything = md + rj.stdout
leaks = [s for s in SECRETS if s in everything or s[:12] in everything]
assert not leaks, f"LEAKED: {leaks}"

expected = [
    "stateful resource will be REPLACED (forced by: engine_version)",
    "database publicly accessible", "deletion protection being DISABLED",
    'Allow with Action "*"', "GitHub OIDC trust without a `sub` condition",
    'Principal "*" without conditions', "S3 public access block not fully enabled",
    "ingress from the internet on ports 22-22", "security control will be deleted",
    "IMDSv2 not enforced", "drifted outside Terraform", "**Risk: HIGH**",
    "value (sensitive)", "user_data (redacted)", "api_key (redacted)",
    'instance_type: "t3.small" -> "m6i.large"',
]
missing = [e for e in expected if e not in md]
assert not missing, f"missing findings: {missing}\n{md}"
assert "data.aws_caller_identity" not in md and "aws_s3_bucket.logs" not in md, "no-op/read must be hidden"
assert subprocess.run([sys.executable, S, "plan.json", "--fail-on", "high"], capture_output=True).returncode == 3
low = subprocess.run([sys.executable, S, "plan_low.json", "--fail-on", "high"], capture_output=True, text=True)
assert low.returncode == 0 and "**Risk: LOW**" in low.stdout
print(f"summarizer: {len(expected)}/{len(expected)} findings present, 0 leaks across {len(SECRETS)} planted secrets - PASS")
