"""GO-20 v68: bind verified witness succession to independent anchor custody.

Conservative policy: publication witnesses must still be active in the terminal
register. Historical witnesses that have since retired require a future
epoch-aware protocol, not an exception to this gate.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_witness_authority_succession import assess as assess_v67
from pr_independent_anchor_custody import assess as assess_v66


def verdict(errors):
    return {"schema": "palaco.go20-integrated-authority-custody-verdict.v1",
            "integrated_evidence_valid": not errors, "errors": errors,
            "decision": "HOLD", "authorization": "DENY",
            "physical_custody_verified": False, "external_authority_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin):
    try:
        validate_shape(integration_pin)
        if (type(integration_pin) is not dict or set(integration_pin) != {
                "history_sha256", "succession_pin_sha256", "custody_pin_sha256",
                "publication_head_sha256"}
                or not all(is_hex(v, 64) for v in integration_pin.values())):
            return verdict(["invalid_integration_pin"])
        succession = assess_v67(history, succession_pin)
        if (succession.get("succession_valid") is not True
                or succession.get("decision") != "HOLD"
                or succession.get("authorization") != "DENY"):
            return verdict(["v67_reverification_failed"])
        custody = assess_v66(left, left_pin, right, right_pin, head,
                             receipts, trust, custody_pin)
        if (custody.get("custody_evidence_valid") is not True
                or custody.get("decision") != "HOLD"
                or custody.get("authorization") != "DENY"):
            return verdict(["v66_reverification_failed"])
        for field, obj in (("history_sha256", history),
                           ("succession_pin_sha256", succession_pin),
                           ("custody_pin_sha256", custody_pin),
                           ("publication_head_sha256", head)):
            if canonical_hash(obj) != integration_pin[field]:
                return verdict(["integration_anchor_mismatch:" + field])
        terminal = history["entries"][-1]["register"]
        active = terminal["members"]
        revoked = set(terminal["revoked_keys"])
        for view in (left, right):
            for rec in view["rounds"]:
                evidence = rec["evidence"]
                witnesses = evidence["witness_trust"]["members"]
                if evidence["independent_pin"]["quorum"] < terminal["quorum"]:
                    return verdict(["publication_quorum_below_authority_floor"])
                for wid, member in witnesses.items():
                    expected = active.get(wid)
                    if (expected is None or member["status"] != "active"
                            or member["public_key_hex"] in revoked
                            or any(member[k] != expected[k] for k in
                                   ("public_key_hex", "organization_id", "domain_id"))):
                        return verdict(["publication_witness_not_currently_authorized"])
        # Separate custody from all historical authority roles, not just
        # the witnesses that appear in a particular publication bundle.
        historical_keys, organizations, domains = set(revoked), set(), set()
        for entry in history["entries"]:
            for member in entry["register"]["members"].values():
                historical_keys.add(member["public_key_hex"])
                organizations.add(member["organization_id"])
                domains.add(member["domain_id"])
        for member in trust.values():
            if (member["public_key_hex"] in historical_keys
                    or member["organization_id"] in organizations
                    or member["domain_id"] in domains):
                return verdict(["authority_custody_role_overlap"])
        return verdict([])
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_integrated_evidence"])
