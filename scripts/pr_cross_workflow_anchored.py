"""Digest-bound retrieval with externally pinned workflow attempts.

The caller must obtain and authenticate the anchor independently. Matching
digests do not themselves establish trusted custody, freshness, or authorization.
"""
import hashlib
import hmac
import json
import re

from scripts.pr_cross_workflow_evidence import ROLES, valid_id, valid_sha, REPOSITORY
from scripts.pr_cross_workflow_retrieval import retrieve, MAX_LOG

HEX64 = re.compile(r"[0-9a-f]{64}")
PREFIX = "/repos/" + REPOSITORY + "/actions/"


def assess_anchored(pin, anchor, get_json, get_log):
    def denied(reason):
        return {"evidence_consistent": False, "digest_binding_verified": False,
                "sources_verified": 0, "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False, "merge_authorized": False,
                "deployment_authorized": False, "errors": [reason]}

    if type(pin) is not dict or set(pin) != {"repository", "commit", "tree", "sources"}:
        return denied("invalid_pin")
    if pin["repository"] != REPOSITORY or not valid_sha(pin["commit"]) or not valid_sha(pin["tree"]):
        return denied("invalid_subject")
    if type(pin["sources"]) is not dict or pin["sources"].keys() != ROLES:
        return denied("invalid_roster")
    for item in pin["sources"].values():
        if type(item) is not dict or item.keys() != {"run_id", "job_id"} or not all(valid_id(v) for v in item.values()):
            return denied("invalid_source")
    if type(anchor) is not dict or anchor.keys() != {"pin_sha256", "sources"}:
        return denied("invalid_anchor")
    digest = hashlib.sha256(json.dumps(pin, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
    if type(anchor["pin_sha256"]) is not str or not hmac.compare_digest(digest, anchor["pin_sha256"]):
        return denied("pin_digest_mismatch")
    sources = anchor["sources"]
    if type(sources) is not dict or sources.keys() != ROLES:
        return denied("invalid_anchor_roster")
    attempts = {}
    jobs = {}
    for role, source in sources.items():
        if (type(source) is not dict or source.keys() != {"run_attempt", "log_sha256"}
                or not valid_id(source["run_attempt"])
                or type(source["log_sha256"]) is not str
                or not HEX64.fullmatch(source["log_sha256"])):
            return denied("invalid_source_anchor")
        rid = pin["sources"][role]["run_id"]
        jid = pin["sources"][role]["job_id"]
        if rid in attempts and attempts[rid] != source["run_attempt"]:
            return denied("attempt_conflict")
        if jid in jobs:
            return denied("duplicate_job")
        attempts[rid] = source["run_attempt"]
        jobs[jid] = (rid, source)

    def metadata(path):
        value = get_json(path)
        if type(value) is not dict:
            raise ValueError("metadata")
        if path.startswith(PREFIX + "runs/"):
            attempt = attempts[int(path.rsplit("/", 1)[1])]
        elif path.startswith(PREFIX + "jobs/"):
            rid, source = jobs[int(path.rsplit("/", 1)[1])]
            attempt = source["run_attempt"]
        else:
            raise ValueError("path")
        actual = value.get("run_attempt")
        if not valid_id(actual) or actual != attempt:
            raise ValueError("attempt_mismatch")
        return value

    def log(path, limit):
        jid = int(path.split("/")[-2])
        data = get_log(path, limit)
        if type(data) is not bytes or not 0 < len(data) <= min(MAX_LOG, limit):
            raise ValueError("log_size")
        if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), jobs[jid][1]["log_sha256"]):
            raise ValueError("log_digest_mismatch")
        return data

    result = retrieve(pin, metadata, log)
    result["digest_binding_verified"] = result["evidence_consistent"]
    return result
