"""Bounded read-only GitHub evidence retrieval.

The injected transport must authenticate GitHub independently. This module
checks returned metadata and log identities, not signatures or authorization.
"""
import re
from scripts.pr_cross_workflow_evidence import assess, valid_id, valid_sha, ROLES, REPOSITORY

WORKFLOWS = {
    "go18/advisory-evaluation": "go-18-advisory-evaluation.yml",
    "go20/advisory-tests": "go-20-pr-hold-assessor.yml",
    "go20/disposable-postgres": "go-20-pr-hold-assessor.yml",
    "postgres/resolution": "postgres-only-candidate.yml",
}
MAX_LOG = 16 * 1024 * 1024
MARKER = re.compile(r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z )?(subject_commit|subject_tree)=([0-9a-f]{40})")


def retrieve(pin, get_json, get_log):
    """Fetch exact run/job IDs using fixed relative API paths; never follow URLs."""
    def denied(reason):
        return {"evidence_consistent": False, "sources_verified": 0,
                "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False,
                "merge_authorized": False, "deployment_authorized": False,
                "errors": [reason]}
    if type(pin) is not dict or set(pin) != {"repository", "commit", "tree", "sources"}:
        return denied("invalid_pin")
    if pin["repository"] != REPOSITORY or not valid_sha(pin["commit"]) or not valid_sha(pin["tree"]):
        return denied("invalid_subject")
    sources = pin["sources"]
    if type(sources) is not dict or sources.keys() != ROLES:
        return denied("invalid_source_roster")
    for source in sources.values():
        if (type(source) is not dict or source.keys() != {"run_id", "job_id"}
                or not all(valid_id(v) for v in source.values())):
            return denied("invalid_source_pin")
    prefix = "/repos/" + REPOSITORY + "/actions/"
    observations = []
    runs = {}
    try:
        for role in sorted(ROLES):
            source = sources[role]
            rid, jid = source["run_id"], source["job_id"]
            if rid not in runs:
                runs[rid] = get_json(prefix + "runs/" + str(rid))
            run = runs[rid]
            if (type(run) is not dict or run.get("id") != rid
                    or run.get("head_sha") != pin["commit"]
                    or run.get("status") != "completed" or run.get("conclusion") != "success"
                    or run.get("path") != ".github/workflows/" + WORKFLOWS[role]
                    or type(run.get("repository")) is not dict
                    or run["repository"].get("full_name") != REPOSITORY
                    or type(run.get("head_repository")) is not dict
                    or run["head_repository"].get("full_name") != REPOSITORY):
                return denied("run_metadata_mismatch")
            job = get_json(prefix + "jobs/" + str(jid))
            if (type(job) is not dict or job.get("id") != jid or job.get("run_id") != rid
                    or job.get("name") != role.split("/")[1]
                    or job.get("status") != "completed" or job.get("conclusion") != "success"):
                return denied("job_metadata_mismatch")
            log = get_log(prefix + "jobs/" + str(jid) + "/logs", MAX_LOG)
            if type(log) is not bytes or len(log) > MAX_LOG:
                return denied("invalid_log_size")
            markers = {"subject_commit": set(), "subject_tree": set()}
            for line in log.decode("utf-8", errors="strict").splitlines():
                match = MARKER.fullmatch(line)
                if match:
                    markers[match[1]].add(match[2])
            if markers["subject_commit"] != {pin["commit"]} or markers["subject_tree"] != {pin["tree"]}:
                return denied("log_subject_mismatch")
            observations.append({"role": role, "repository": REPOSITORY,
                                 "commit": pin["commit"], "tree": pin["tree"],
                                 "run_id": rid, "job_id": jid, "conclusion": "success"})
    except Exception:
        return denied("retrieval_failed")
    return assess(observations, pin)
