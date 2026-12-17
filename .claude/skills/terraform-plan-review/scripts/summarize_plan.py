#!/usr/bin/env python3
"""Summarise a Terraform plan JSON (`terraform show -json tfplan`) into a REDACTED review.

Safe to hand to an LLM or post on a PR:
  * never prints values Terraform marks sensitive (before_sensitive / after_sensitive),
  * never prints values of attributes whose names look secret-ish,
  * never prints policy documents, user_data, or any non-scalar value,
  * truncates long scalars.
Security checks inspect full values internally but only report findings, not values.

Usage:
  summarize_plan.py plan.json [plan2.json ...] [--label dev] [--format md|json]
                    [--output FILE] [--fail-on high|medium|never]
Exit codes: 0 ok, 3 risk >= --fail-on threshold, 1 usage/parse error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RISK_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}

STATEFUL = {
    "aws_db_instance", "aws_rds_cluster", "aws_s3_bucket", "aws_dynamodb_table",
    "aws_efs_file_system", "aws_kms_key", "aws_ebs_volume", "aws_elasticache_cluster",
    "aws_elasticache_replication_group", "aws_eks_cluster", "aws_route53_zone",
    "aws_secretsmanager_secret", "aws_opensearch_domain", "aws_elasticsearch_domain",
    "aws_docdb_cluster", "aws_neptune_cluster", "aws_redshift_cluster", "aws_msk_cluster",
    "aws_backup_vault", "aws_ecr_repository", "aws_cloudwatch_log_group", "aws_sqs_queue",
    "aws_kinesis_stream", "aws_fsx_lustre_file_system", "aws_memorydb_cluster",
}
SECURITY_SERVICES = {
    "aws_cloudtrail", "aws_flow_log", "aws_guardduty_detector",
    "aws_config_configuration_recorder", "aws_securityhub_account",
    "aws_securityhub_standards_subscription", "aws_accessanalyzer_analyzer",
    "aws_s3_bucket_public_access_block", "aws_s3_account_public_access_block",
    "aws_ebs_encryption_by_default", "aws_wafv2_web_acl_association",
}
SECRET_NAME = re.compile(
    r"(pass(word)?|secret|token|private|credential|user_data|certificate_body|"
    r"\bkey$|_key$|api_key|auth|connection_string|^env$|environment|variables|"
    r"cert|signature|session|cookie|salt)", re.I)
SAFE_NAME_EXCEPTIONS = re.compile(r"(kms_key_id|kms_key_arn|key_name|key_id|public_key_fingerprint|"
                                  r"ssh_key_name|key_pair|partition_key|hash_key|range_key|sort_key)$", re.I)
POLICY_ATTRS = {"policy", "assume_role_policy", "inline_policy", "access_policies", "key_policy",
                "bucket_policy", "resource_policy"}
WRITE_VERB = re.compile(r":(?!(Describe|List|Get|Head|Lookup|Search|BatchGet|Query|Scan|Select|View|Filter|Validate))", re.I)


# ---------------------------------------------------------------- helpers
def is_sensitive(marker, key) -> bool:
    if marker is True:
        return True
    if isinstance(marker, dict):
        v = marker.get(key)
        return v is True or (isinstance(v, (dict, list)) and _any_true(v))
    return False


def _any_true(x) -> bool:
    if x is True:
        return True
    if isinstance(x, dict):
        return any(_any_true(v) for v in x.values())
    if isinstance(x, list):
        return any(_any_true(v) for v in x)
    return False


def fmt_value(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        s = v.replace("\n", " ")
        return json.dumps(s if len(s) <= 60 else s[:57] + "...")
    return "(complex)"


def show_scalar(key, before, after, b_sens, a_sens) -> str:
    if is_sensitive(b_sens, key) or is_sensitive(a_sens, key):
        return f"{key} (sensitive)"
    if SECRET_NAME.search(key) and not SAFE_NAME_EXCEPTIONS.search(key):
        return f"{key} (redacted)"
    if key in POLICY_ATTRS or key == "tags" or key == "tags_all":
        return f"{key} (changed)"
    bv = (before or {}).get(key) if isinstance(before, dict) else None
    av = (after or {}).get(key) if isinstance(after, dict) else None
    if isinstance(bv, (dict, list)) or isinstance(av, (dict, list)):
        return f"{key} (changed)"
    return f"{key}: {fmt_value(bv)} -> {fmt_value(av)}"


def changed_keys(change: dict) -> list:
    before = change.get("before") or {}
    after = change.get("after") or {}
    unknown = change.get("after_unknown") or {}
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    keys = set(before) | set(after) | (set(unknown) if isinstance(unknown, dict) else set())
    out = []
    for k in sorted(keys):
        if k in ("tags_all", "id", "arn"):
            continue
        if before.get(k) != after.get(k) or (isinstance(unknown, dict) and _any_true(unknown.get(k))):
            out.append(k)
    return out


def classify(actions: list) -> str:
    a = list(actions or [])
    if a == ["no-op"] or not a:
        return "no-op"
    if a == ["create"]:
        return "create"
    if a == ["update"]:
        return "update"
    if a == ["delete"]:
        return "delete"
    if a == ["read"]:
        return "read"
    if a == ["forget"]:
        return "forget"
    if set(a) == {"create", "delete"}:
        return "replace"
    return "+".join(a)


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


# ---------------------------------------------------------------- security checks
def check_policy_doc(raw, addr, attr, findings):
    try:
        doc = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return
    if not isinstance(doc, dict):
        return
    for st in as_list(doc.get("Statement")):
        if not isinstance(st, dict) or st.get("Effect") != "Allow":
            continue
        actions = [str(a) for a in as_list(st.get("Action"))]
        resources = [str(r) for r in as_list(st.get("Resource"))]
        principal = st.get("Principal")
        cond = st.get("Condition")
        if "*" in actions or "*:*" in actions:
            findings.append(("HIGH", addr, f"{attr}: Allow with Action \"*\""))
        elif any(a.lower() in ("iam:*", "sts:*", "kms:*", "s3:*", "organizations:*") for a in actions) \
                and "*" in resources:
            findings.append(("HIGH", addr, f"{attr}: service-wide wildcard action on Resource \"*\""))
        elif "*" in resources and any(WRITE_VERB.search(a) for a in actions):
            findings.append(("MEDIUM", addr, f"{attr}: write actions on Resource \"*\""))
        if principal == "*" or (isinstance(principal, dict) and "*" in as_list(principal.get("AWS"))):
            sev = "MEDIUM" if cond else "HIGH"
            findings.append((sev, addr, f"{attr}: Principal \"*\"" + (" (has conditions - verify)" if cond else " without conditions")))
        if isinstance(principal, dict):
            fed = " ".join(str(p) for p in as_list(principal.get("Federated")))
            if "token.actions.githubusercontent.com" in fed:
                cond_s = json.dumps(cond or {})
                if ":sub" not in cond_s:
                    findings.append(("HIGH", addr, f"{attr}: GitHub OIDC trust without a `sub` condition"))
                elif re.search(r"repo:[^\"]+/\*", cond_s) or '"repo:*' in cond_s:
                    findings.append(("HIGH", addr, f"{attr}: GitHub OIDC `sub` wildcards across repos"))


def open_ingress(cidrs4, cidrs6, from_port, to_port, protocol, addr, findings, label):
    world = ("0.0.0.0/0" in (cidrs4 or [])) or ("::/0" in (cidrs6 or []))
    if not world:
        return
    try:
        fp, tp = int(from_port or 0), int(to_port or 0)
    except (TypeError, ValueError):
        fp, tp = 0, 65535
    if str(protocol) in ("-1", "all"):
        fp, tp = 0, 65535
    if (fp, tp) in ((80, 80), (443, 443)):
        findings.append(("LOW", addr, f"{label}: world-open {fp}/tcp (expected only on public load balancers)"))
    else:
        findings.append(("HIGH", addr, f"{label}: ingress from the internet on ports {fp}-{tp}"))


def security_checks(rc: dict, kind: str, findings: list):
    t = rc.get("type", "")
    addr = rc.get("address", "?")
    ch = rc.get("change") or {}
    after = ch.get("after") if isinstance(ch.get("after"), dict) else {}
    before = ch.get("before") if isinstance(ch.get("before"), dict) else {}

    if kind in ("delete", "replace"):
        if t in STATEFUL:
            reason = ""
            rp = ch.get("replace_paths")
            if kind == "replace" and rp:
                reason = " (forced by: " + ", ".join(".".join(str(p) for p in path) for path in rp[:5]) + ")"
            findings.append(("HIGH", addr, f"stateful resource will be {'REPLACED' if kind == 'replace' else 'DESTROYED'}{reason}"))
        elif t in SECURITY_SERVICES:
            findings.append(("HIGH", addr, f"security control will be {kind}d"))
        else:
            findings.append(("MEDIUM", addr, f"resource will be {kind}d"))
    if kind == "forget":
        findings.append(("LOW", addr, "removed from state without destroying (removed block)"))
    if kind not in ("create", "update", "replace"):
        return

    if t.startswith("aws_iam_"):
        findings.append(("MEDIUM", addr, "IAM change - review who gains what"))
    for attr in POLICY_ATTRS:
        val = after.get(attr)
        if isinstance(val, str) and val.strip().startswith("{"):
            check_policy_doc(val, addr, attr, findings)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and isinstance(item.get("policy"), str):
                    check_policy_doc(item["policy"], addr, f"{attr}.policy", findings)

    if t == "aws_security_group":
        for rule in as_list(after.get("ingress")):
            if isinstance(rule, dict):
                open_ingress(rule.get("cidr_blocks"), rule.get("ipv6_cidr_blocks"), rule.get("from_port"),
                             rule.get("to_port"), rule.get("protocol"), addr, findings, "security group")
    if t == "aws_security_group_rule" and after.get("type") == "ingress":
        open_ingress(after.get("cidr_blocks"), after.get("ipv6_cidr_blocks"), after.get("from_port"),
                     after.get("to_port"), after.get("protocol"), addr, findings, "security group rule")
    if t == "aws_vpc_security_group_ingress_rule":
        open_ingress([after.get("cidr_ipv4")], [after.get("cidr_ipv6")], after.get("from_port"),
                     after.get("to_port"), after.get("ip_protocol"), addr, findings, "ingress rule")

    if t in ("aws_s3_bucket_public_access_block", "aws_s3_account_public_access_block"):
        flags = ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets")
        if any(after.get(f) is False for f in flags):
            findings.append(("HIGH", addr, "S3 public access block not fully enabled"))
    if t == "aws_s3_bucket_acl" and after.get("acl") in ("public-read", "public-read-write", "authenticated-read"):
        findings.append(("HIGH", addr, f"public bucket ACL `{after.get('acl')}`"))

    if t in ("aws_db_instance", "aws_rds_cluster", "aws_docdb_cluster", "aws_neptune_cluster"):
        if after.get("storage_encrypted") is False:
            findings.append(("HIGH", addr, "database storage not encrypted"))
        if after.get("publicly_accessible") is True:
            findings.append(("HIGH", addr, "database publicly accessible"))
    if before.get("deletion_protection") is True and after.get("deletion_protection") is False:
        findings.append(("HIGH", addr, "deletion protection being DISABLED"))
    if t == "aws_ebs_volume" and after.get("encrypted") is False:
        findings.append(("MEDIUM", addr, "EBS volume not encrypted"))
    if t == "aws_kms_key" and after.get("enable_key_rotation") is False:
        findings.append(("MEDIUM", addr, "KMS key rotation disabled"))
    if t == "aws_cloudtrail" and after.get("enable_logging") is False:
        findings.append(("HIGH", addr, "CloudTrail logging disabled"))
    if t in ("aws_instance", "aws_launch_template"):
        mo = as_list(after.get("metadata_options"))
        if mo and isinstance(mo[0], dict) and mo[0].get("http_tokens") not in (None, "required"):
            findings.append(("MEDIUM", addr, "IMDSv2 not enforced (http_tokens != required)"))
    if t == "aws_cloudwatch_log_group" and not after.get("retention_in_days"):
        findings.append(("LOW", addr, "log group without retention (never expires)"))


# ---------------------------------------------------------------- main
def summarize(plan: dict, label: str) -> dict:
    rows, findings, counts = [], [], {}
    for rc in plan.get("resource_changes", []) or []:
        if rc.get("mode") == "data":
            continue
        ch = rc.get("change") or {}
        kind = classify(ch.get("actions"))
        if kind in ("no-op", "read"):
            continue
        counts[kind] = counts.get(kind, 0) + 1
        details = []
        if kind in ("update", "replace"):
            for k in changed_keys(ch)[:12]:
                details.append(show_scalar(k, ch.get("before"), ch.get("after"),
                                           ch.get("before_sensitive"), ch.get("after_sensitive")))
        rows.append({"action": kind, "address": rc.get("address"), "type": rc.get("type"),
                     "changes": details, "reason": rc.get("action_reason", "")})
        security_checks(rc, kind, findings)

    drift = [d.get("address") for d in plan.get("resource_drift", []) or []
             if classify((d.get("change") or {}).get("actions")) not in ("no-op", "read")]
    outputs = []
    for name, oc in (plan.get("output_changes") or {}).items():
        k = classify(oc.get("actions"))
        if k != "no-op":
            sens = bool(oc.get("before_sensitive") or oc.get("after_sensitive"))
            outputs.append(f"{name} ({k}{', sensitive' if sens else ''})")

    total = sum(counts.values())
    if total > 50:
        findings.append(("MEDIUM", "(plan)", f"large change set: {total} resources"))
    if drift:
        findings.append(("MEDIUM", "(plan)", f"{len(drift)} resource(s) drifted outside Terraform"))
    risk = "LOW"
    for sev, _, _ in findings:
        if RISK_ORDER[sev] > RISK_ORDER[risk]:
            risk = sev
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda f: (order[f[0]], f[1]))
    return {"label": label, "risk": risk, "counts": counts, "total": total, "rows": rows,
            "findings": [{"severity": s, "address": a, "message": m} for s, a, m in findings],
            "drift": drift, "outputs": outputs,
            "terraform_version": plan.get("terraform_version", "?"),
            "errored": bool(plan.get("errored"))}


def to_markdown(s: dict) -> str:
    c = s["counts"]
    parts = [f"{c.get(k, 0)} {k}" for k in ("create", "update", "replace", "delete", "forget") if c.get(k)]
    lines = [f"### Plan summary: `{s['label']}`",
             f"**Risk: {s['risk']}** — {', '.join(parts) if parts else 'no changes'}"
             f"  ·  Terraform {s['terraform_version']}" + ("  ·  **PLAN ERRORED**" if s["errored"] else ""), ""]
    if s["findings"]:
        lines += ["#### Risk findings", ""]
        for f in s["findings"][:40]:
            lines.append(f"- **{f['severity']}** `{f['address']}` — {f['message']}")
        if len(s["findings"]) > 40:
            lines.append(f"- ... {len(s['findings']) - 40} more")
        lines.append("")
    if s["rows"]:
        lines += ["#### Changes", "", "| Action | Address | Changed attributes |", "|---|---|---|"]
        prio = {"delete": 0, "replace": 1, "update": 2, "create": 3, "forget": 4}
        for r in sorted(s["rows"], key=lambda r: (prio.get(r["action"], 9), r["address"]))[:100]:
            ch = "; ".join(r["changes"]).replace("|", "\\|") or "—"
            lines.append(f"| {r['action']} | `{r['address']}` | {ch} |")
        if len(s["rows"]) > 100:
            lines.append(f"| ... | {len(s['rows']) - 100} more | |")
        lines.append("")
    if s["drift"]:
        lines += ["#### Drift detected (changed outside Terraform)", ""] + [f"- `{d}`" for d in s["drift"][:30]] + [""]
    if s["outputs"]:
        lines += ["#### Output changes", "", ", ".join(s["outputs"]), ""]
    lines.append("_Values marked sensitive or secret-like are redacted; policy documents are analysed but not shown._")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plans", nargs="+")
    ap.add_argument("--label", help="label (default: parent dir name or file stem)")
    ap.add_argument("--format", choices=["md", "json"], default="md")
    ap.add_argument("--output")
    ap.add_argument("--fail-on", choices=["high", "medium", "never"], default="never")
    a = ap.parse_args(argv)

    summaries = []
    for p in a.plans:
        path = Path(p)
        try:
            plan = json.loads(path.read_text())
        except (OSError, ValueError) as e:
            print(f"error: cannot read plan JSON {p}: {e}", file=sys.stderr)
            return 1
        label = a.label if (a.label and len(a.plans) == 1) else (
            path.parent.name if path.parent.name not in ("", ".") else path.stem)
        summaries.append(summarize(plan, label))

    if a.format == "json":
        out = json.dumps(summaries if len(summaries) > 1 else summaries[0], indent=2)
    else:
        out = "\n\n---\n\n".join(to_markdown(s) for s in summaries)
    if a.output:
        Path(a.output).write_text(out + "\n")
    else:
        print(out)

    worst = max((RISK_ORDER[s["risk"]] for s in summaries), default=0)
    threshold = {"high": 2, "medium": 1, "never": 99}[a.fail_on]
    return 3 if worst >= threshold else 0


if __name__ == "__main__":
    sys.exit(main())
