"""Bind signed CI evidence to the externally pinned terminal witness epoch."""
from scripts.pr_audit_integrity import canonical_hash
from scripts.pr_cross_workflow_signed import assess_signed
from scripts.pr_witness_authority_succession import assess as assess_history


def assess_current(pin, anchor, history, history_pin, external_pin, signatures,
                   get_json, get_log):
    def deny(reason):
        return {"evidence_consistent": False, "signed_anchor_valid": False,
                "succession_binding_valid": False, "signatures_verified": 0,
                "digest_binding_verified": False, "sources_verified": 0,
                "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False, "merge_authorized": False,
                "deployment_authorized": False, "errors": [reason]}
    try:
        prior = assess_history(history, history_pin)
        if prior.get("succession_valid") is not True:
            return deny("invalid_witness_succession")
        terminal = history["entries"][-1]["register"]
        if not 2 <= terminal["quorum"] <= len(terminal["members"]) <= 5:
            return deny("unsupported_terminal_quorum")
        trust = {wid: dict(member, status="active")
                 for wid, member in terminal["members"].items()}
        if (type(external_pin) is not dict or external_pin.keys() != {
                "anchor_sha256", "trust_sha256", "quorum"}
                or external_pin["trust_sha256"] != canonical_hash(trust)
                or external_pin["quorum"] != terminal["quorum"]):
            return deny("terminal_trust_binding_mismatch")
        result = assess_signed(pin, anchor, trust, external_pin, signatures,
                               get_json, get_log)
        result["succession_binding_valid"] = result["signed_anchor_valid"] is True
        return result
    except Exception:
        return deny("succession_binding_failed")
