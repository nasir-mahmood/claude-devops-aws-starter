#!/usr/bin/env python3
"""Setup wizard for a fresh copy of this starter (stdlib only, Python 3.9+).

  python3 scripts/setup.py init      # 1. personalise placeholders (org/repo, account, region, bucket, owners)
  python3 scripts/setup.py backend   # 2. after `terraform apply` in bootstrap/: fill envs/*/backend.tf
  python3 scripts/setup.py github    # 3. print (or --apply with gh) GitHub variables + environments

Every command supports --dry-run. `init` is interactive unless all values are passed as flags
or --yes is given (accept detected defaults).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_OWNER = "nasir-mahmood"            # CODEOWNERS default in the upstream template
ENVS = ["dev", "prod"]

C = {"b": "\033[1m", "g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "x": "\033[0m"}
if not sys.stdout.isatty():
    C = {k: "" for k in C}


def say(msg, color="x"):
    print(f"{C[color]}{msg}{C['x']}")


# ------------------------------------------------------------------ helpers
def git_remote() -> tuple:
    try:
        url = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return "", ""
    m = re.search(r"github\.com[:/]([^/]+)/([^/.]+?)(?:\.git)?$", url)
    return (m.group(1), m.group(2)) if m else ("", "")


def ask(label, default="", validate=None, assume_yes=False):
    if assume_yes and default and (not validate or validate(default)):
        return default
    while True:
        val = input(f"  {label}{f' [{default}]' if default else ''}: ").strip() or default
        if not val:
            say("    required", "r")
            continue
        if validate and not validate(val):
            say("    invalid value", "r")
            continue
        return val


def sub_file(path: Path, pairs, dry):
    """Apply regex substitutions to a file; report changes."""
    if not path.exists():
        return
    src = path.read_text()
    new = src
    for pat, repl in pairs:
        new = re.sub(pat, repl, new, flags=re.M)
    if new != src:
        say(f"  {'would update' if dry else 'updated'} {path.relative_to(ROOT)}", "g")
        if not dry:
            path.write_text(new)


def write_file(path: Path, content: str, dry, overwrite=False):
    if path.exists() and not overwrite:
        say(f"  kept existing {path.relative_to(ROOT)}", "y")
        return
    say(f"  {'would write' if dry else 'wrote'} {path.relative_to(ROOT)}", "g")
    if not dry:
        path.write_text(content)


is_account = lambda v: bool(re.fullmatch(r"\d{12}", v))                                   # noqa: E731
is_region = lambda v: bool(re.fullmatch(r"[a-z]{2}(-gov)?-[a-z]+-\d", v))                # noqa: E731
is_bucket = lambda v: bool(re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", v)) and ".." not in v  # noqa: E731
is_slug = lambda v: bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", v))                 # noqa: E731
is_handle = lambda v: bool(re.fullmatch(r"@[A-Za-z0-9-]+(/[A-Za-z0-9._-]+)?", v))       # noqa: E731


# ------------------------------------------------------------------ init
def cmd_init(a):
    say("\n== Personalise this repository ==\n", "b")
    d_owner, d_repo = git_remote()
    owner = a.github_owner or ask("GitHub owner (user or org)", d_owner, is_slug, a.yes)
    repo = a.github_repo or ask("GitHub repository name", d_repo or ROOT.name, is_slug, a.yes)
    account = a.account_id or ask("AWS account ID (12 digits)", "", is_account, False)
    region = a.region or ask("AWS region", "us-east-1", is_region, a.yes)
    prefix = a.name_prefix or ask("Name prefix for global names (e.g. org slug)", owner.lower(), is_slug, a.yes)
    bucket = a.state_bucket or ask("Terraform state bucket name", f"{prefix.lower()}-tfstate-{account}", is_bucket, a.yes)
    team = a.owner_team or ask("Owning team (tag)", "platform", is_slug, a.yes)
    cost = a.cost_center or ask("Cost center (tag)", "eng-platform", is_slug, a.yes)
    codeowner = a.codeowner or ask("CODEOWNERS handle for guardrails (@user or @org/team)", f"@{owner}", is_handle, a.yes)
    dry = a.dry_run
    print()

    for env in ENVS:
        sub_file(ROOT / f"envs/{env}/terraform.tfvars", [
            (r'^(account_id\s*=\s*)"[^"]*"', rf'\g<1>"{account}"'),
            (r'^(region\s*=\s*)"[^"]*"', rf'\g<1>"{region}"'),
            (r'^(owner\s*=\s*)"[^"]*"', rf'\g<1>"{team}"'),
            (r'^(cost_center\s*=\s*)"[^"]*"', rf'\g<1>"{cost}"'),
            (r'^(repository\s*=\s*)"[^"]*"', rf'\g<1>"{owner}/{repo}"'),
            (r'^(name_prefix\s*=\s*)"[^"]*"', rf'\g<1>"{prefix.lower()}"'),
        ], dry)
        sub_file(ROOT / f"envs/{env}/backend.tf", [
            (r'^(\s*bucket\s*=\s*)"[^"]*"', rf'\g<1>"{bucket}"'),
            (r'^(\s*region\s*=\s*)"[^"]*"', rf'\g<1>"{region}"'),
        ], dry)

    tfvars = (ROOT / "bootstrap/terraform.tfvars.example").read_text()
    for k, v in {"account_id": account, "region": region, "owner": team, "github_org": owner,
                 "github_repo": repo, "state_bucket_name": bucket}.items():
        tfvars = re.sub(rf'^({k}\s*=\s*)"[^"]*"', rf'\g<1>"{v}"', tfvars, flags=re.M)
    write_file(ROOT / "bootstrap/terraform.tfvars", tfvars, dry, overwrite=a.force)

    sub_file(ROOT / ".github/CODEOWNERS", [(rf"@{TEMPLATE_OWNER}\b", codeowner)], dry)

    local = json.loads((ROOT / ".claude/settings.local.json.example").read_text())
    local["env"]["AWS_REGION"] = region
    write_file(ROOT / ".claude/settings.local.json", json.dumps(local, indent=2) + "\n", dry)

    for p in list((ROOT / ".claude/hooks").glob("*.py")) + [ROOT / "scripts/validate.sh", ROOT / "tests/run_all.sh",
                                                           ROOT / "scripts/doctor.sh", ROOT / "scripts/demo.sh"]:
        if p.exists() and not dry:
            p.chmod(p.stat().st_mode | 0o111)

    say("\nNext:", "b")
    print("  1. Review the diff:            git diff")
    print("  2. Bootstrap AWS (admin creds): cd bootstrap && terraform init && terraform apply")
    print("  3. Wire the backend:           python3 scripts/setup.py backend")
    print("  4. Configure GitHub:           python3 scripts/setup.py github --apply")
    print("  Full guide: docs/setup.md")


# ------------------------------------------------------------------ bootstrap outputs
def bootstrap_outputs(a) -> dict:
    if a.from_json:
        return json.loads(Path(a.from_json).read_text())
    if not shutil.which("terraform"):
        sys.exit("terraform not found. Install it or pass --from-json <file from `terraform output -json`>.")
    r = subprocess.run(["terraform", f"-chdir={ROOT / 'bootstrap'}", "output", "-json"],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip().startswith("{") or r.stdout.strip() == "{}":
        sys.exit(f"Could not read bootstrap outputs (did you apply bootstrap/?):\n{r.stderr}")
    return json.loads(r.stdout)


def val(outs, key):
    v = outs.get(key)
    return v.get("value") if isinstance(v, dict) and "value" in v else v


# ------------------------------------------------------------------ backend
def cmd_backend(a):
    outs = bootstrap_outputs(a)
    bucket, kms = val(outs, "state_bucket"), val(outs, "state_kms_key_arn")
    if not bucket or not kms:
        sys.exit("bootstrap outputs missing state_bucket / state_kms_key_arn")
    region = kms.split(":")[3]
    for env in ENVS:
        sub_file(ROOT / f"envs/{env}/backend.tf", [
            (r'^(\s*bucket\s*=\s*)"[^"]*"', rf'\g<1>"{bucket}"'),
            (r'^(\s*kms_key_id\s*=\s*)"[^"]*"', rf'\g<1>"{kms}"'),
            (r'^(\s*region\s*=\s*)"[^"]*"', rf'\g<1>"{region}"'),
        ], a.dry_run)
    snippet = val(outs, "aws_config_snippet")
    if snippet:
        say("\nAdd this to ~/.aws/config on every engineer's machine (set source_profile):\n", "b")
        print(snippet)
    say("Then migrate bootstrap state into the bucket: uncomment the backend block in bootstrap/versions.tf "
        "and run `terraform -chdir=bootstrap init -migrate-state`.", "y")


# ------------------------------------------------------------------ github
def cmd_github(a):
    outs = bootstrap_outputs(a)
    gv = val(outs, "github_variables") or {}
    owner, repo = a.github_owner, a.github_repo
    if not owner or not repo:
        d_owner, d_repo = git_remote()
        owner, repo = owner or d_owner, repo or d_repo
    if not owner or not repo:
        sys.exit("Pass --github-owner and --github-repo (no GitHub origin remote detected).")
    full = f"{owner}/{repo}"
    reviewer = a.prod_reviewer or owner
    cmds = []
    envs_seen = set()
    for key, value in gv.items():
        scope, name = [s.strip() for s in key.split(":", 1)]
        if scope == "repo":
            cmds.append(["gh", "variable", "set", name, "--repo", full, "--body", value])
        elif scope.startswith("environment "):
            env = scope.split(" ", 1)[1]
            if env not in envs_seen:
                envs_seen.add(env)
                body = {"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}
                if env == "prod":
                    body["reviewers"] = [{"type": "User", "id": f"<id of {reviewer}>"}]
                    body["wait_timer"] = 0
                    body["prevent_self_review"] = bool(a.prevent_self_review)
                cmds.append(["gh", "api", "-X", "PUT", f"repos/{full}/environments/{env}", "--input", "-",
                             json.dumps(body)])
                cmds.append(["gh", "api", "-X", "POST",
                             f"repos/{full}/environments/{env}/deployment-branch-policies",
                             "-f", "name=main", "-f", "type=branch"])
            cmds.append(["gh", "variable", "set", name, "--repo", full, "--env", env, "--body", value])

    say(f"\n== GitHub configuration for {full} ==\n", "b")
    if not a.apply:
        for c in cmds:
            if "--input" in c:
                body = c[-1].replace(f'"<id of {reviewer}>"', f"$(gh api users/{reviewer} -q .id)")
                print(" ".join(c[:-1]) + f" <<< \"{body.replace(chr(34), chr(92) + chr(34)).replace(chr(92) + chr(34) + '$(', '$(').replace('.id)' + chr(92) + chr(34), '.id)')}\"")
            else:
                print(" ".join(f"'{x}'" if " " in x else x for x in c))
        say("\nRe-run with --apply to execute these with the GitHub CLI (gh auth login first).", "y")
    else:
        if not shutil.which("gh"):
            sys.exit("GitHub CLI `gh` not found: https://cli.github.com")
        rid = subprocess.run(["gh", "api", f"users/{reviewer}", "-q", ".id"], capture_output=True, text=True).stdout.strip()
        for c in cmds:
            inp = None
            if "--input" in c:
                inp = c[-1].replace(f'"<id of {reviewer}>"', rid or "0")
                c = c[:-1]
            shown = " ".join(c[:6]) + (" ..." if len(c) > 6 else "")
            if a.dry_run:
                say(f"  [dry-run] {shown}", "y")
                continue
            r = subprocess.run(c, input=inp, capture_output=True, text=True)
            ok = r.returncode == 0 or "already exists" in (r.stderr + r.stdout)
            say(f"  {'ok ' if ok else 'ERR'} {shown}", "g" if ok else "r")
            if not ok:
                print("     " + (r.stderr or r.stdout).strip()[:300])
    say("\nStill manual (Settings): branch protection on main (required checks: validate, plan (dev), plan (prod)),"
        " secret scanning + push protection, Claude auth (see docs/setup.md#claude).", "y")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("init", help="personalise placeholders")
    for f in ("github-owner", "github-repo", "account-id", "region", "name-prefix", "state-bucket",
              "owner-team", "cost-center", "codeowner"):
        p.add_argument(f"--{f}")
    p.add_argument("--yes", action="store_true", help="accept detected defaults without prompting")
    p.add_argument("--force", action="store_true", help="overwrite bootstrap/terraform.tfvars if present")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_init)

    p = sp.add_parser("backend", help="fill envs/*/backend.tf from bootstrap outputs")
    p.add_argument("--from-json", help="file with `terraform -chdir=bootstrap output -json`")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_backend)

    p = sp.add_parser("github", help="GitHub variables + environments")
    p.add_argument("--from-json")
    p.add_argument("--github-owner")
    p.add_argument("--github-repo")
    p.add_argument("--prod-reviewer", help="GitHub login required to approve prod (default: owner)")
    p.add_argument("--prevent-self-review", action="store_true", help="needs 2+ people in the team")
    p.add_argument("--apply", action="store_true", help="execute with gh instead of printing")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_github)

    a = ap.parse_args()
    try:
        a.fn(a)
    except KeyboardInterrupt:
        print("\naborted")
        sys.exit(130)


if __name__ == "__main__":
    main()
