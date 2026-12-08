"""Signed, externally pinned cross-workflow evidence anchors. Advisory only."""
import re
from scripts.pr_audit_integrity import canonical_hash, is_hex
from scripts.pr_attestation_chain import verify_signature
from scripts.pr_cross_workflow_anchored import assess_anchored

SCHEMA = "palaco.go20-cross-workflow-anchor-signature.v1"
REPOSITORY = "Maurits-pixe/PALACO"
IDENTITY = re.compile(r"[A-Za-z0-9._-]{1,128}")


def identity(value):
    return type(value) is str and IDENTITY.fullmatch(value) is not None


def statement(anchor_digest, trust_digest, quorum, witness_id):
    return {"schema": SCHEMA, "repository": REPOSITORY,
            "anchor_sha256": anchor_digest, "trust_sha256": trust_digest,
            "quorum": quorum, "witness_id": witness_id,
            "decision": "HOLD", "authorization": "DENY"}


def assess_signed(pin, anchor, trust, external_pin, signatures, get_json, get_log):
    def deny(reason):
        return {"evidence_consistent": False, "signed_anchor_valid": False,
                "digest_binding_verified": False, "sources_verified": 0,
                "signatures_verified": 0, "decision": "HOLD", "authorization": "DENY",
                "external_provenance_verified": False, "merge_authorized": False,
                "deployment_authorized": False, "errors": [reason]}
    try:
        if (type(external_pin) is not dict or external_pin.keys() != {
                "anchor_sha256", "trust_sha256", "quorum"}
                or not is_hex(external_pin["anchor_sha256"], 64)
                or not is_hex(external_pin["trust_sha256"], 64)
                or type(external_pin["quorum"]) is not int
                or not 2 <= external_pin["quorum"] <= 5):
            return deny("invalid_external_pin")
        q = external_pin["quorum"]
        if type(trust) is not dict or not q <= len(trust) <= 5:
            return deny("invalid_trust_roster")
        keys, orgs, domains = set(), set(), set()
        for wid, member in trust.items():
            if (not identity(wid) or type(member) is not dict or member.keys() != {
                    "public_key_hex", "organization_id", "domain_id", "status"}
                    or not is_hex(member["public_key_hex"], 64)
                    or not identity(member["organization_id"])
                    or not identity(member["domain_id"])
                    or member["status"] not in ("active", "revoked")):
                return deny("invalid_witness")
            key, org, domain = (member[k] for k in ("public_key_hex", "organization_id", "domain_id"))
            if key in keys or org in orgs or domain in domains:
                return deny("overlapping_witness_identity")
            keys.add(key)
            orgs.add(org)
            domains.add(domain)
        if canonical_hash(trust) != external_pin["trust_sha256"]:
            return deny("trust_digest_mismatch")
        # Validate fixed-size anchor structure before serializing attacker input.
        from scripts.pr_cross_workflow_evidence import ROLES, valid_id
        if (type(anchor) is not dict or anchor.keys() != {"pin_sha256", "sources"}
                or not is_hex(anchor["pin_sha256"], 64)
                or type(anchor["sources"]) is not dict or anchor["sources"].keys() != ROLES):
            return deny("invalid_anchor")
        for entry in anchor["sources"].values():
            if (type(entry) is not dict or entry.keys() != {"run_attempt", "log_sha256"}
                    or not valid_id(entry["run_attempt"]) or not is_hex(entry["log_sha256"], 64)):
                return deny("invalid_anchor_source")
        if canonical_hash(anchor) != external_pin["anchor_sha256"]:
            return deny("anchor_digest_mismatch")
        if type(signatures) is not list or not q <= len(signatures) <= 5:
            return deny("invalid_signature_quorum")
        seen = set()
        for item in signatures:
            if (type(item) is not dict or item.keys() != {"witness_id", "signature_ed25519_hex"}
                    or not identity(item["witness_id"]) or item["witness_id"] not in trust
                    or item["witness_id"] in seen or not is_hex(item["signature_ed25519_hex"], 128)):
                return deny("invalid_or_duplicate_signature")
            wid = item["witness_id"]
            if trust[wid]["status"] != "active":
                return deny("revoked_witness")
            msg = statement(external_pin["anchor_sha256"], external_pin["trust_sha256"], q, wid)
            if verify_signature(trust[wid]["public_key_hex"], item["signature_ed25519_hex"], msg) is not None:
                return deny("invalid_witness_signature")
            seen.add(wid)
        result = assess_anchored(pin, anchor, get_json, get_log)
        result["signed_anchor_valid"] = result["digest_binding_verified"] is True
        result["signatures_verified"] = len(seen)
        return result
    except Exception:
        return deny("signed_anchor_verification_failed")
