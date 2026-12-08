"""Offline reconciliation of externally pinned CI subject observations.

This validates consistency, not authenticity or authorization.
"""
import re

ROLES = frozenset({
    "go18/advisory-evaluation",
    "go20/advisory-tests",
    "go20/disposable-postgres",
    "postgres/resolution",
})
REPOSITORY = "Maurits-pixe/PALACO"
FIELDS = frozenset({"role", "repository", "commit", "tree", "run_id",
                    "job_id", "conclusion"})
PIN_FIELDS = frozenset({"repository", "commit", "tree", "sources"})
HEX40 = re.compile(r"[0-9a-f]{40}")


def valid_sha(value):
    return type(value) is str and HEX40.fullmatch(value) is not None


def valid_id(value):
    return type(value) is int and 0 < value <= 2**63 - 1


def assess(observations, pin):
    verdict = {
        "evidence_consistent": False, "sources_verified": 0,
        "decision": "HOLD", "authorization": "DENY",
        "external_provenance_verified": False,
        "merge_authorized": False, "deployment_authorized": False,
        "errors": [],
    }

    def reject(reason):
        verdict["errors"].append(reason)
        return verdict

    if type(pin) is not dict or pin.keys() != PIN_FIELDS:
        return reject("invalid_pin")
    if (pin["repository"] != REPOSITORY or not valid_sha(pin["commit"])
            or not valid_sha(pin["tree"])):
        return reject("invalid_subject")
    sources = pin["sources"]
    if type(sources) is not dict or sources.keys() != ROLES:
        return reject("invalid_source_roster")
    for value in sources.values():
        if (type(value) is not dict or value.keys() != {"run_id", "job_id"}
                or not valid_id(value["run_id"]) or not valid_id(value["job_id"])):
            return reject("invalid_source_pin")
    if len({v["job_id"] for v in sources.values()}) != len(ROLES):
        return reject("duplicate_pinned_job")
    if sources["go20/advisory-tests"]["run_id"] != sources["go20/disposable-postgres"]["run_id"]:
        return reject("go20_run_mismatch")
    if len({v["run_id"] for v in sources.values()}) != 3:
        return reject("workflow_run_collision")
    if type(observations) is not list or len(observations) != len(ROLES):
        return reject("incomplete_observations")
    seen = set()
    for item in observations:
        if type(item) is not dict or item.keys() != FIELDS:
            return reject("invalid_observation")
        role = item["role"]
        if type(role) is not str or role not in ROLES or role in seen:
            return reject("invalid_or_duplicate_role")
        if item["repository"] != REPOSITORY:
            return reject("repository_mismatch")
        if not valid_sha(item["commit"]) or item["commit"] != pin["commit"]:
            return reject("commit_mismatch")
        if not valid_sha(item["tree"]) or item["tree"] != pin["tree"]:
            return reject("tree_mismatch")
        if (not valid_id(item["run_id"]) or not valid_id(item["job_id"])
                or item["run_id"] != sources[role]["run_id"]
                or item["job_id"] != sources[role]["job_id"]):
            return reject("source_identity_mismatch")
        if item["conclusion"] != "success":
            return reject("source_not_successful")
        seen.add(role)
    verdict["sources_verified"] = len(seen)
    verdict["evidence_consistent"] = True
    return verdict
