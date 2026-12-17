"""Shared test fixtures: a synthetic Terraform plan full of risky changes and fake secrets."""
import json
from pathlib import Path

# Fake secrets are assembled at runtime so secret scanners (GitHub push protection, gitleaks)
# never see a literal key in the repository.
SECRETS = [
    "Super" + "SecretDBPass1!",
    "AKIA" + "IOSFODNN7" + "EXAMPLE",
    "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCYEXAMPLEKEY",
    "#!/bin/bash export TO" + "KEN=xyz123",
    "s3cr3t-" + "api-key-value",
]


def make_plans(directory) -> list:
    """Write plan.json (risky, with planted secrets) and plan_low.json into `directory`."""
    plan = {
     "format_version":"1.2","terraform_version":"1.11.4",
     "resource_changes":[
      {"address":"module.db.aws_db_instance.this","mode":"managed","type":"aws_db_instance","change":{
         "actions":["delete","create"],
         "before":{"engine_version":"15.4","instance_class":"db.t3.medium","password":SECRETS[0],"storage_encrypted":True,"deletion_protection":True,"publicly_accessible":False},
         "after":{"engine_version":"16.1","instance_class":"db.t3.medium","password":SECRETS[0],"storage_encrypted":True,"deletion_protection":False,"publicly_accessible":True},
         "after_unknown":{"id":True},"before_sensitive":{"password":True},"after_sensitive":{"password":True},
         "replace_paths":[["engine_version"]]}},
      {"address":"aws_iam_role.gha","mode":"managed","type":"aws_iam_role","change":{"actions":["create"],"before":None,
         "after":{"name":"gha","assume_role_policy":json.dumps({"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Federated":"arn:aws:iam::1:oidc-provider/token.actions.githubusercontent.com"},"Action":"sts:AssumeRoleWithWebIdentity","Condition":{"StringEquals":{"token.actions.githubusercontent.com:aud":"sts.amazonaws.com"}}}]})},
         "after_unknown":{},"before_sensitive":False,"after_sensitive":{}}},
      {"address":"aws_iam_policy.admin","mode":"managed","type":"aws_iam_policy","change":{"actions":["update"],
         "before":{"policy":json.dumps({"Statement":[{"Effect":"Allow","Action":"s3:GetObject","Resource":"*"}]}),"description":"x"},
         "after":{"policy":json.dumps({"Statement":[{"Effect":"Allow","Action":"*","Resource":"*"}]}),"description":"x"},
         "after_unknown":{},"before_sensitive":{},"after_sensitive":{}}},
      {"address":"aws_security_group.web","mode":"managed","type":"aws_security_group","change":{"actions":["update"],
         "before":{"ingress":[]},"after":{"ingress":[{"cidr_blocks":["0.0.0.0/0"],"ipv6_cidr_blocks":[],"from_port":22,"to_port":22,"protocol":"tcp"},{"cidr_blocks":["0.0.0.0/0"],"from_port":443,"to_port":443,"protocol":"tcp"}]},
         "after_unknown":{},"before_sensitive":{},"after_sensitive":{}}},
      {"address":"aws_instance.app","mode":"managed","type":"aws_instance","change":{"actions":["update"],
         "before":{"instance_type":"t3.small","user_data":SECRETS[3],"metadata_options":[{"http_tokens":"required"}]},
         "after":{"instance_type":"m6i.large","user_data":SECRETS[3]+" changed","metadata_options":[{"http_tokens":"optional"}]},
         "after_unknown":{},"before_sensitive":{},"after_sensitive":{}}},
      {"address":"aws_ssm_parameter.api","mode":"managed","type":"aws_ssm_parameter","change":{"actions":["update"],
         "before":{"value":"old","description":"a"},"after":{"value":SECRETS[4],"description":"b"},
         "after_unknown":{},"before_sensitive":{"value":True},"after_sensitive":{"value":True}}},
      {"address":"aws_lambda_function.fn","mode":"managed","type":"aws_lambda_function","change":{"actions":["update"],
         "before":{"memory_size":128,"environment":[{"variables":{"AWS_SECRET":SECRETS[2]}}],"api_key":SECRETS[1]},
         "after":{"memory_size":256,"environment":[{"variables":{"AWS_SECRET":SECRETS[2]+"x"}}],"api_key":SECRETS[1]+"Z"},
         "after_unknown":{},"before_sensitive":{},"after_sensitive":{}}},
      {"address":"aws_s3_bucket_public_access_block.b","mode":"managed","type":"aws_s3_bucket_public_access_block","change":{"actions":["update"],
         "before":{"block_public_acls":True,"block_public_policy":True},"after":{"block_public_acls":True,"block_public_policy":False},
         "after_unknown":{},"before_sensitive":{},"after_sensitive":{}}},
      {"address":"aws_s3_bucket_policy.b","mode":"managed","type":"aws_s3_bucket_policy","change":{"actions":["create"],"before":None,
         "after":{"policy":json.dumps({"Statement":[{"Effect":"Allow","Principal":"*","Action":"s3:GetObject","Resource":"arn:aws:s3:::b/*"}]})},
         "after_unknown":{},"before_sensitive":False,"after_sensitive":{}}},
      {"address":"aws_cloudwatch_log_group.l","mode":"managed","type":"aws_cloudwatch_log_group","change":{"actions":["create"],"before":None,"after":{"name":"x","retention_in_days":0},"after_unknown":{},"after_sensitive":{}}},
      {"address":"aws_flow_log.vpc","mode":"managed","type":"aws_flow_log","change":{"actions":["delete"],"before":{"id":"fl-1"},"after":None}},
      {"address":"data.aws_caller_identity.c","mode":"data","type":"aws_caller_identity","change":{"actions":["read"]}},
      {"address":"aws_s3_bucket.logs","mode":"managed","type":"aws_s3_bucket","change":{"actions":["no-op"]}},
     ],
     "resource_drift":[{"address":"aws_security_group.legacy","change":{"actions":["update"]}}],
     "output_changes":{"db_password":{"actions":["update"],"before_sensitive":True,"after_sensitive":True,"after":SECRETS[0]},"bucket":{"actions":["no-op"]}},
    }
    json.dump(plan, open(Path(directory) / "plan.json", "w"))
    json.dump({"format_version":"1.2","terraform_version":"1.11.4","resource_changes":[{"address":"aws_s3_bucket.x","mode":"managed","type":"aws_s3_bucket","change":{"actions":["create"],"before":None,"after":{"bucket":"x"},"after_unknown":{"arn":True}}}]}, open(Path(directory) / "plan_low.json", "w"))
    return SECRETS
