"""Single advisory entry point for epoch-bound GitHub evidence verification."""
from scripts.pr_cross_workflow_epoch import assess_epoch
from scripts.pr_cross_workflow_https import GitHubReadOnlyTransport


def verify_candidate(pin, anchor, history, history_pin, external, signatures,
                     *, token, download_hosts=(), timeout=15):
    """External pins and download hosts must be independently authenticated."""
    try:
        transport = GitHubReadOnlyTransport(token, timeout=timeout,
                                            download_hosts=download_hosts)
        return assess_epoch(pin, anchor, history, history_pin, external,
                            signatures, transport.get_json, transport.get_log)
    except Exception:
        return {"epoch_binding_valid": False, "evidence_consistent": False,
                "digest_binding_verified": False, "signatures_verified": 0,
                "sources_verified": 0, "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False, "merge_authorized": False,
                "deployment_authorized": False, "errors": ["entry_point_failed"]}
