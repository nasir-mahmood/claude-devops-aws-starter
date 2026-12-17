import json, subprocess, sys, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
HOOK = str(ROOT / ".claude/hooks/protect-files.py")
P = str(ROOT)
cases = [
 ("Read", {"file_path": P+"/envs/dev/main.tf"}, None),
 ("Read", {"file_path": P+"/envs/dev/terraform.tfstate"}, "deny"),
 ("Read", {"file_path": "envs/dev/.terraform/terraform.tfstate"}, "deny"),
 ("Read", {"file_path": os.path.expanduser("~/.aws/credentials")}, "deny"),
 ("Read", {"file_path": os.path.expanduser("~/.aws/config")}, None),
 ("Read", {"file_path": P+"/envs/dev/plan.json"}, "deny"),
 ("Read", {"file_path": P+"/.env"}, "deny"),
 ("Read", {"file_path": P+"/envs/dev/secrets.tfvars"}, "deny"),
 ("Read", {"file_path": P+"/envs/dev/terraform.tfvars"}, None),
 ("Edit", {"file_path": P+"/.claude/settings.json","new_string":"x"}, "deny"),
 ("Write", {"file_path": P+"/.claude/hooks/guard-bash.py","content":"x"}, "deny"),
 ("Edit", {"file_path": P+"/.github/workflows/terraform.yml","new_string":"x"}, "ask"),
 ("Edit", {"file_path": P+"/bootstrap/main.tf","new_string":"x"}, "ask"),
 ("Edit", {"file_path": P+"/envs/prod/backend.tf","new_string":"x"}, "ask"),
 ("Write", {"file_path": "/etc/hosts","content":"x"}, "deny"),
 ("Write", {"file_path": os.path.expanduser("~/.bashrc"),"content":"x"}, "deny"),
 ("Write", {"file_path": P+"/modules/x/main.tf","content":'resource "aws_db_instance" "x" {\n  password = "' + "Super" + "Secret123" + '"\n}'}, "deny"),
 ("Write", {"file_path": P+"/modules/x/main.tf","content":'resource "aws_db_instance" "x" {\n  password = var.db_password\n  manage_master_user_password = true\n}'}, None),
 ("Write", {"file_path": P+"/modules/x/main.tf","content":'access_key = "' + "AKIA" + "IOSFODNN7EXAMPLE" + '"'}, "deny"),
 ("MultiEdit", {"file_path": P+"/modules/x/main.tf","edits":[{"old_string":"a","new_string":"-----BEGIN RSA " + "PRIVATE KEY-----"}]}, "deny"),
 ("Write", {"file_path": P+"/modules/x/README.md","content":"# hello"}, None),
]
fails=0
for tool, ti, exp in cases:
    inp=json.dumps({"tool_name":tool,"tool_input":ti,"cwd":P})
    r=subprocess.run([sys.executable,HOOK],input=inp,capture_output=True,text=True,env=dict(os.environ,CLAUDE_PROJECT_DIR=P))
    got=json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout.strip() else None
    ok=got==exp; fails+= not ok
    print("PASS" if ok else "FAIL", f"{str(exp):5} got={str(got):5}", tool, ti.get("file_path"), r.stderr[:200])
print(f"\n{len(cases)-fails}/{len(cases)} passed"); sys.exit(1 if fails else 0)
