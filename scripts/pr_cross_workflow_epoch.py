"""Epoch-bound witness signatures over CI evidence; no release authority."""
from scripts.pr_audit_integrity import canonical_hash, is_hex
from scripts.pr_attestation_chain import verify_signature
from scripts.pr_witness_authority_succession import assess as assess_history
from scripts.pr_cross_workflow_anchored import assess_anchored
from scripts.pr_cross_workflow_evidence import ROLES, valid_id, REPOSITORY
from scripts.pr_cross_workflow_signed import identity

SCHEMA = "palaco.go20-cross-workflow-epoch-signature.v1"


def statement(external, witness_id):
    return {"schema": SCHEMA, "repository": REPOSITORY,
            "anchor_sha256": external["anchor_sha256"],
            "history_sha256": external["history_sha256"],
            "history_pin_sha256": external["history_pin_sha256"],
            "epoch": external["epoch"], "terminal_sha256": external["terminal_sha256"],
            "quorum": external["quorum"], "witness_id": witness_id,
            "decision": "HOLD", "authorization": "DENY"}


def assess_epoch(pin, anchor, history, history_pin, external, signatures, get_json, get_log):
    def deny(reason):
        return {"epoch_binding_valid": False, "evidence_consistent": False,
                "digest_binding_verified": False, "signatures_verified": 0,
                "sources_verified": 0, "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False, "merge_authorized": False,
                "deployment_authorized": False, "errors": [reason]}
    try:
        if (type(external) is not dict or external.keys() != {
                "anchor_sha256", "history_sha256", "history_pin_sha256",
                "epoch", "terminal_sha256", "quorum"}
                or not all(is_hex(external[k], 64) for k in (
                    "anchor_sha256", "history_sha256", "history_pin_sha256", "terminal_sha256"))
                or not valid_id(external["epoch"])
                or type(external["quorum"]) is not int or not 2 <= external["quorum"] <= 5):
            return deny("invalid_epoch_pin")
        if assess_history(history, history_pin).get("succession_valid") is not True:
            return deny("invalid_history")
        terminal = history["entries"][-1]["register"]
        members = terminal["members"]
        q = external["quorum"]
        if (external["history_sha256"] != canonical_hash(history)
                or external["history_pin_sha256"] != canonical_hash(history_pin)
                or external["terminal_sha256"] != canonical_hash(terminal)
                or external["epoch"] != terminal["epoch"]
                or q != terminal["quorum"] or not q <= len(members) <= 5):
            return deny("epoch_history_mismatch")
        if (type(anchor) is not dict or anchor.keys() != {"pin_sha256", "sources"}
                or not is_hex(anchor["pin_sha256"], 64)
                or type(anchor["sources"]) is not dict or anchor["sources"].keys() != ROLES):
            return deny("invalid_anchor")
        for entry in anchor["sources"].values():
            if (type(entry) is not dict or entry.keys() != {"run_attempt", "log_sha256"}
                    or not valid_id(entry["run_attempt"]) or not is_hex(entry["log_sha256"], 64)):
                return deny("invalid_anchor_source")
        if canonical_hash(anchor) != external["anchor_sha256"]:
            return deny("anchor_mismatch")
        if type(signatures) is not list or not q <= len(signatures) <= len(members):
            return deny("insufficient_quorum")
        seen = set()
        for item in signatures:
            if (type(item) is not dict or item.keys() != {"witness_id", "signature_ed25519_hex"}
                    or not identity(item["witness_id"]) or item["witness_id"] not in members
                    or item["witness_id"] in seen or not is_hex(item["signature_ed25519_hex"], 128)):
                return deny("invalid_signature")
            wid = item["witness_id"]
            if verify_signature(members[wid]["public_key_hex"], item["signature_ed25519_hex"],
                                statement(external, wid)) is not None:
                return deny("epoch_signature_invalid")
            seen.add(wid)
        result = assess_anchored(pin, anchor, get_json, get_log)
        result["epoch_binding_valid"] = result["digest_binding_verified"] is True
        result["signatures_verified"] = len(seen)
        return result
    except Exception:
        return deny("epoch_verification_failed")
