#!/usr/bin/env python3
"""PreToolUse guard for the Bash tool (stdlib only, Python 3.8+).

Returns a JSON permissionDecision (deny / ask / allow) on stdout with exit 0, or prints
nothing so the normal permission rules in .claude/settings.json apply.
The guard fails CLOSED: any internal error denies the command.

How it works
  1. Structured pass: shlex-tokenise, split on ; && || | &, strip wrappers
     (env, sudo, timeout, xargs, VAR=x ...), recurse into `bash -c '...'`,
     then apply per-program rules (terraform, aws, kubectl/helm, git, rm, curl, docker ...).
  2. Raw sweep: regexes over the full string to catch commands hidden in $(...),
     backticks or quoted strings. Hits there ASK rather than deny.
  3. `allow` is only emitted when EVERY command in the line is a known read-only
     AWS call using the agent profile and nothing else matched.

This is a guardrail against mistakes and prompt injection, not a security boundary.
The real boundary is the IAM role behind AWS_PROFILE=claude-readonly.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

AGENT_PROFILE = "claude-readonly"

# ---------- sensitive paths ----------
ALWAYS_SECRET = re.compile(
    r"(\.tfstate(\.backup)?\b|/\.terraform/|(^|/)\.env(\.[\w-]+)?$|\.pem$|\.key$|\.p12$|\.pfx$|"
    r"\.aws/credentials|\.aws/sso/cache|\.aws/cli/cache|\.ssh/|id_rsa|id_ed25519|id_ecdsa|"
    r"credentials\.tfrc\.json|(^|/)secrets?[\w.-]*\.tfvars$|\.kube/config)",
    re.I,
)
PLAN_FILE = re.compile(r"(^|/)(tfplan[\w.-]*|plan[\w.-]*\.json)$", re.I)
PLAN_FILE_OK_PROGRAMS = {"terraform", "tofu", "rm", "ls", "mv"}
SUMMARIZER = "summarize_plan.py"

# ---------- terraform ----------
TF_DENY = {"apply", "destroy", "import", "force-unlock", "taint", "untaint",
           "console", "login", "logout", "output"}
TF_STATE_OK = {"list"}

# ---------- aws ----------
AWS_OPTS_WITH_VALUE = {"--profile", "--region", "--output", "--query", "--endpoint-url",
                       "--cli-read-timeout", "--cli-connect-timeout", "--color",
                       "--ca-bundle", "--cli-binary-format"}
AWS_SECRET_OPS = {
    ("secretsmanager", "get-secret-value"), ("secretsmanager", "batch-get-secret-value"),
    ("kms", "decrypt"), ("iam", "create-access-key"), ("sts", "get-session-token"),
    ("sts", "get-federation-token"), ("configure", "export-credentials"),
    ("configure", "get"), ("configure", "set"), ("configure", "import"),
    ("ecr", "get-login-password"), ("ecr", "get-authorization-token"),
    ("lambda", "get-function"),               # presigned URL to the code package
    ("rds", "generate-db-auth-token"), ("codeartifact", "get-authorization-token"),
    ("ec2", "get-password-data"), ("cognito-identity", "get-credentials-for-identity"),
    ("sso", "get-role-credentials"), ("iam", "get-credential-report"),
}
AWS_ASK_OPS = {("sts", "assume-role"), ("sts", "assume-role-with-web-identity"),
               ("ssm", "start-session"), ("eks", "get-token"),
               ("dynamodb", "scan"), ("dynamodb", "query"), ("dynamodb", "get-item"),
               ("dynamodb", "batch-get-item"), ("logs", "start-live-tail"),
               ("lambda", "get-function-configuration"), ("s3api", "get-object"),
               ("s3api", "select-object-content")}
AWS_READ_PREFIXES = ("describe-", "list-", "get-", "head-", "lookup-", "search-",
                     "filter-log-events", "batch-get-", "validate-", "simulate-",
                     "estimate-", "preview-", "check-")
AWS_S3_ASK = {"cp", "sync", "presign"}

# ---------- kubernetes ----------
K8S_MUTATING = {"apply", "create", "delete", "edit", "patch", "replace", "scale",
                "rollout", "drain", "cordon", "uncordon", "taint", "label", "annotate",
                "set", "exec", "cp", "port-forward", "run", "expose", "autoscale", "debug"}
HELM_MUTATING = {"install", "upgrade", "uninstall", "delete", "rollback"}
K8S_OPTS_WITH_VALUE = {"-n", "--namespace", "--context", "--kube-context", "--cluster",
                       "--user", "--kubeconfig", "-l", "--selector", "-c", "--container",
                       "-f", "--filename", "-o", "--output", "--values", "--set", "--version"}

# ---------- misc ----------
WRAPPERS = {"sudo", "doas", "env", "time", "nohup", "nice", "command", "exec", "builtin",
            "stdbuf", "ionice", "caffeinate"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
INTERPRETERS = SHELLS | {"python", "python3", "node", "perl", "ruby", "php"}
READERS = {"cat", "less", "more", "head", "tail", "bat", "strings", "xxd", "od", "base64",
           "grep", "egrep", "rg", "sed", "awk", "jq", "yq", "cut", "sort", "uniq", "wc",
           "cp", "scp", "rsync", "tar", "zip", "gzip", "openssl", "python", "python3",
           "node", "ruby", "perl", "vim", "vi", "nano", "code", "diff", "file", "tee", "nl"}
SEPARATORS = {";", "&&", "||", "|", "&", "|&", ";;", "\n"}

RAW_PATTERNS = [
    (re.compile(r"\b(terraform|tofu)\b[^|;&\n]*\b(apply|destroy|import|force-unlock|taint|output)\b"),
     "terraform state-changing/secret-revealing subcommand"),
    (re.compile(r"\b(terraform|tofu)\b[^|;&\n]*\bstate\s+(rm|mv|push|pull|show|replace-provider)\b"),
     "terraform state manipulation"),
    (re.compile(r"\bget-secret-value\b|\bssm\b[^|;&\n]*\bget-parameters?(-by-path)?\b|\bexport-credentials\b"),
     "secret retrieval"),
    (re.compile(r"\bgit\s+push\b[^|;&\n]*(\s-f\b|--force)"), "force push"),
    (re.compile(r"\.tfstate\b|\.aws/credentials|\.ssh/id_"), "sensitive file reference"),
]


class Decision(Exception):
    def __init__(self, kind: str, reason: str):
        super().__init__(reason)
        self.kind, self.reason = kind, reason


def deny(reason: str):
    raise Decision("deny", reason)


def ask(reason: str):
    raise Decision("ask", reason)


# ---------------------------------------------------------------------------
def tokenize(cmd: str) -> list:
    out = []
    for line in cmd.replace("\\\n", " ").split("\n"):
        lex = shlex.shlex(line, posix=True, punctuation_chars=";&|")
        lex.whitespace_split = True
        lex.commenters = ""
        out.extend(list(lex))
        out.append("\n")
    return out


def split_segments(tokens: list) -> list:
    """Return [(tokens, separator_that_follows)]. `2>&1` style tokens are re-glued."""
    segs, cur = [], []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        # re-glue redirections like 2>&1 / >&2 that shlex split on '&'
        if t == "&" and cur and cur[-1].endswith(">") and i + 1 < len(tokens) and tokens[i + 1].isdigit():
            cur[-1] = cur[-1] + "&" + tokens[i + 1]
            i += 2
            continue
        if t in SEPARATORS:
            if cur:
                segs.append((cur, t))
            cur = []
        else:
            cur.append(t)
        i += 1
    if cur:
        segs.append((cur, ""))
    return segs


def strip_wrappers(tokens: list) -> list:
    toks = list(tokens)
    while toks:
        t = toks[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", t):          # VAR=value prefix
            toks.pop(0)
            continue
        base = os.path.basename(t)
        if base in ("sudo", "doas"):
            deny("sudo/doas is not allowed for the agent.")
        if base in WRAPPERS:
            toks.pop(0)
            while toks and (toks[0].startswith("-") or (base == "env" and "=" in toks[0])):
                toks.pop(0)
            if base == "env" and not toks:
                deny("Dumping environment variables can leak credentials.")
            continue
        if base == "timeout":
            toks.pop(0)
            while toks and toks[0].startswith("-"):
                toks.pop(0)
            if toks:
                toks.pop(0)                                          # duration
            continue
        if base == "xargs":
            toks.pop(0)
            while toks and toks[0].startswith("-"):
                flag = toks.pop(0)
                if flag in ("-I", "-n", "-P", "-L", "-d", "-E", "-s") and toks:
                    toks.pop(0)
            continue
        break
    return toks


def positional(args: list, opts_with_value=frozenset()) -> list:
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a in opts_with_value:
            i += 2
            continue
        if not a.startswith("-"):
            out.append(a)
        i += 1
    return out


def has_redirect_to_file(tokens: list) -> bool:
    for i, t in enumerate(tokens):
        if t in (">", ">>") and i + 1 < len(tokens):
            return True
        if re.fullmatch(r"1?>>?[^&\s]+", t):
            return True
    return False


def in_prod_context(args: list, cwd: str) -> bool:
    return bool(re.search(r"envs/prod\b|-chdir=\S*prod\b", " ".join(args))) or bool(
        re.search(r"/envs/prod(/|$)", cwd or ""))


# ---------------------------------------------------------------------------
def check_terraform(prog, args, seg, cwd):
    pos = positional(args)
    if not pos:
        return None
    sub, rest = pos[0], pos[1:]
    if sub in ("output", "console"):
        deny(f"`{prog} {sub}` can print sensitive values from state. Read outputs from the module code or ask a human.")
    if sub in TF_DENY:
        deny(f"`{prog} {sub}` is blocked for the agent. Changes reach AWS only via PR -> CI plan "
             f"-> human approval -> CI apply.")
    if sub == "state" and (not rest or rest[0] not in TF_STATE_OK):
        deny(f"`{prog} state {rest[0] if rest else ''}` is blocked; only `state list` is allowed.")
    if sub == "workspace" and rest and rest[0] == "delete":
        deny("Deleting workspaces is blocked.")
    if sub == "show":
        files = [a for a in rest if a not in (">", ">>")]
        if not files:
            deny("`terraform show` without a plan file prints current state. Pass a plan file.")
        if "-json" in args and not has_redirect_to_file(seg):
            deny("Raw `terraform show -json` exposes sensitive values. Redirect it to a file and run "
                 f"`python3 .claude/skills/terraform-plan-review/scripts/{SUMMARIZER} <file>`.")
    if sub == "plan" and in_prod_context(args, cwd):
        deny("Local plans are dev-only (claude-readonly cannot read prod state). "
             "Write the change; CI produces the prod plan on the PR.")
    return None


def check_aws(args):
    profile, i, pos = None, 0, []
    while i < len(args):
        a = args[i]
        if a in AWS_OPTS_WITH_VALUE:
            if a == "--profile" and i + 1 < len(args):
                profile = args[i + 1]
            i += 2
            continue
        if a.startswith("--profile="):
            profile = a.split("=", 1)[1]
        if not a.startswith("-"):
            pos.append(a)
        i += 1
    effective = profile or os.environ.get("AWS_PROFILE", "")
    svc = pos[0] if pos else None
    op = pos[1] if len(pos) > 1 else None
    if not svc or not op:
        return None
    if (svc, op) in AWS_SECRET_OPS or (svc == "ssm" and op.startswith("get-parameter")):
        deny(f"`aws {svc} {op}` retrieves secrets or credentials and is blocked for the agent.")
    if profile and profile != AGENT_PROFILE:
        ask(f"AWS call with profile `{profile}` (not `{AGENT_PROFILE}`); confirm this is intended.")
    if (svc, op) in AWS_ASK_OPS:
        ask(f"`aws {svc} {op}` reads data or creates a session; confirm.")
    if svc == "s3":
        if op == "ls":
            return "allow" if effective == AGENT_PROFILE else None
        if op in AWS_S3_ASK:
            ask(f"`aws s3 {op}` moves data; confirm source and destination.")
        deny(f"`aws s3 {op}` mutates S3. Use Terraform via PR.")
    if op.startswith(AWS_READ_PREFIXES):
        return "allow" if effective == AGENT_PROFILE else None
    deny(f"`aws {svc} {op}` looks mutating. Infrastructure changes go through Terraform + PR.")


def check_k8s(prog, args):
    ctx = ""
    for i, a in enumerate(args):
        if a in ("--context", "--kube-context") and i + 1 < len(args):
            ctx = args[i + 1]
        elif a.startswith(("--context=", "--kube-context=")):
            ctx = a.split("=", 1)[1]
    pos = positional(args, K8S_OPTS_WITH_VALUE)
    verb = pos[0] if pos else ""
    is_prod = bool(re.search(r"prod", ctx, re.I))
    if prog == "kubectl" and verb == "get" and len(pos) > 1 and re.fullmatch(r"secrets?(/.*)?", pos[1]):
        if any(a in ("-o", "--output") or a.startswith(("-o", "--output=")) for a in args):
            deny("Dumping Kubernetes secret values is blocked.")
    mutating = (prog == "kubectl" and verb in K8S_MUTATING) or (prog == "helm" and verb in HELM_MUTATING)
    if mutating:
        if is_prod:
            deny(f"`{prog} {verb}` against a prod context is blocked. Use GitOps/CI.")
        ask(f"`{prog} {verb}` mutates the cluster (context `{ctx or 'current'}`); confirm.")
    return None


def check_git(args):
    pos = positional(args, {"-m", "-C", "-c", "--message", "-F"})
    sub = pos[0] if pos else ""
    if sub == "push":
        if any(a in ("-f", "--mirror", "--delete", "-d") or a.startswith("--force") for a in args) \
                or any(p.startswith("+") for p in pos[1:]):
            deny("Force / mirror / delete pushes are blocked.")
        if any(re.search(r"(^|:)(main|master|production|prod)$", p) for p in pos[1:]):
            deny("Pushing directly to a protected branch is blocked. Open a PR.")
    if sub == "commit" and any(a in ("--no-verify", "-n") for a in args):
        deny("`git commit --no-verify` bypasses pre-commit security checks.")
    if sub == "reset" and "--hard" in args:
        ask("`git reset --hard` discards work; confirm.")
    if sub == "clean" and any(a.startswith("-") and "f" in a for a in args):
        ask("`git clean -f` deletes untracked files; confirm.")
    if sub == "config" and any("hookspath" in a.lower() for a in args):
        deny("Changing core.hooksPath is blocked.")
    return None


def check_rm(args, project: Path):
    targets = [a for a in args if not a.startswith("-")]
    for t in targets:
        if t in ("/", "~", "~/", "$HOME", "..", "../", "*", ".", "./", "/*") or t.startswith("~/"):
            deny(f"`rm {t}` is blocked.")
        if Path(t).name == ".git":
            deny("Deleting .git is blocked.")
        p = Path(os.path.expanduser(t))
        if p.is_absolute():
            try:
                p.resolve().relative_to(project.resolve())
            except ValueError:
                deny(f"`rm` outside the project ({t}) is blocked.")
    return None


def check_network(prog, args):
    upload = {"-T", "--upload-file", "-F", "--form", "--data-binary", "-d", "--data",
              "--data-raw", "--data-urlencode", "--post-file", "--body-file"}
    for i, a in enumerate(args):
        if a in upload and i + 1 < len(args) and "@" in args[i + 1]:
            deny(f"`{prog}` uploading a local file is blocked (possible exfiltration).")
        if re.match(r"(-d|-F|--data[\w-]*=|--form=|--upload-file=|--post-file=)@?", a) and "@" in a:
            deny(f"`{prog}` uploading a local file is blocked (possible exfiltration).")
    return None


def check_sensitive_args(prog, args):
    joined = " ".join(args)
    for a in args:
        if ALWAYS_SECRET.search(a):
            deny(f"`{prog}` touching `{a}` is blocked: state, credentials and keys are off-limits.")
        if PLAN_FILE.search(a) and prog in READERS and prog not in PLAN_FILE_OK_PROGRAMS \
                and SUMMARIZER not in joined:
            deny(f"Reading raw plan files exposes sensitive values. Use {SUMMARIZER}.")


# ---------------------------------------------------------------------------
def analyse(cmd: str, cwd: str, project: Path, depth: int = 0) -> list:
    """Return a list of per-command verdicts: 'allow' or None. Raises Decision on deny/ask."""
    if depth > 4:
        ask("Deeply nested shell command; please review it manually.")
    try:
        tokens = tokenize(cmd)
    except ValueError:
        ask("Could not parse this command (unbalanced quotes?); please review it manually.")
    segs = split_segments(tokens)
    verdicts = []
    for idx, (seg, sep) in enumerate(segs):
        toks = strip_wrappers(seg)
        if not toks:
            continue
        prog = os.path.basename(toks[0])
        args = toks[1:]

        if prog in ("curl", "wget") and sep in ("|", "|&") and idx + 1 < len(segs):
            nxt = strip_wrappers(segs[idx + 1][0])
            if nxt and os.path.basename(nxt[0]) in INTERPRETERS:
                deny("Piping a download into an interpreter is blocked.")

        if prog in SHELLS and "-c" in args:
            i = args.index("-c")
            if i + 1 < len(args):
                verdicts.extend(analyse(args[i + 1], cwd, project, depth + 1))
                continue
        if prog in ("eval", "source", "."):
            ask(f"`{prog}` hides the real command; please review it manually.")
        if prog == "printenv" and (not args or any(re.search(r"SECRET|TOKEN|PASS|KEY|CRED", a, re.I) for a in args)):
            deny("Dumping environment variables can leak credentials.")
        if prog in ("set", "export", "declare") and (not args or "-p" in args or "-x" in args):
            deny("Dumping environment variables can leak credentials.")

        check_sensitive_args(prog, args)

        verdict = None
        if prog in ("terraform", "tofu"):
            verdict = check_terraform(prog, args, seg, cwd)
        elif prog == "aws":
            verdict = check_aws(args)
        elif prog in ("kubectl", "helm"):
            verdict = check_k8s(prog, args)
        elif prog == "git":
            verdict = check_git(args)
        elif prog == "rm":
            verdict = check_rm(args, project)
        elif prog in ("curl", "wget", "http", "https", "nc", "ncat", "socat"):
            verdict = check_network(prog, args)
        elif prog in ("docker", "podman"):
            if any(re.search(r"(\.aws|\.ssh|\.kube|docker\.sock)", a) for a in args):
                deny("Mounting credentials or the Docker socket into a container is blocked.")
        elif prog in ("crontab", "launchctl", "systemctl"):
            ask(f"`{prog}` changes persistent system configuration; confirm.")
        verdicts.append(verdict)
    return verdicts


def raw_sweep(cmd: str):
    for pat, label in RAW_PATTERNS:
        if pat.search(cmd):
            ask(f"Command text contains a {label} pattern (possibly inside a subshell or string); "
                "please review it manually.")


def log(decision, reason, cmd, project: Path):
    try:
        d = project / ".claude" / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "guard.jsonl", "a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "hook": "guard-bash",
                                "decision": decision, "reason": reason, "command": cmd[:500]}) + "\n")
    except OSError:
        pass


def emit(kind, reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": kind,
        "permissionDecisionReason": f"[guard-bash] {reason}",
    }}))
    sys.exit(0)


def main():
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    cwd = data.get("cwd") or os.getcwd()
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
    if not cmd.strip():
        sys.exit(0)
    try:
        verdicts = analyse(cmd, cwd, project)
        raw_sweep(cmd)
    except Decision as d:
        log(d.kind, d.reason, cmd, project)
        emit(d.kind, d.reason)
    if verdicts and all(v == "allow" for v in verdicts):
        emit("allow", f"read-only AWS call(s) with {AGENT_PROFILE}")
    sys.exit(0)  # no opinion: settings.json permission rules apply


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        emit("deny", f"guard error ({type(e).__name__}: {e}); command blocked. Fix the hook or run it yourself.")
