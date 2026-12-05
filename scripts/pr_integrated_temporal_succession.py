"""GO-20 v72: integrate temporal claims and temporal authority succession.

Conservative additive gate: all v70 authorities must remain active in the
terminal v71 register. Historical role separation covers retired keys too.
External pin provenance and actual UTC time are not established offline.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_independent_temporal_authority import assess as assess_v70
from pr_temporal_authority_succession import assess as assess_v71


def verdict(errors):
    return {"schema": "palaco.go20-integrated-temporal-succession-verdict.v1",
            "integrated_temporal_evidence_valid": not errors,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "external_authority_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin):
    try:
        validate_shape(combined_pin)
        if (type(combined_pin) is not dict or set(combined_pin) != {
                "temporal_history_sha256", "temporal_succession_pin_sha256",
                "temporal_pin_sha256", "epoch_pin_sha256"}
                or not all(is_hex(value, 64) for value in combined_pin.values())):
            return verdict(["invalid_combined_temporal_pin"])
        succession = assess_v71(temporal_history, temporal_succession_pin)
        if (succession.get("succession_valid") is not True
                or succession.get("decision") != "HOLD"
                or succession.get("authorization") != "DENY"):
            return verdict(["v71_reverification_failed"])
        prior = assess_v70(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin)
        if (prior.get("temporal_evidence_valid") is not True
                or prior.get("decision") != "HOLD"
                or prior.get("authorization") != "DENY"):
            return verdict(["v70_reverification_failed"])
        for field, obj in (
                ("temporal_history_sha256", temporal_history),
                ("temporal_succession_pin_sha256", temporal_succession_pin),
                ("temporal_pin_sha256", temporal_pin),
                ("epoch_pin_sha256", epoch_pin)):
            if canonical_hash(obj) != combined_pin[field]:
                return verdict(["combined_temporal_anchor_mismatch:" + field])
        terminal = temporal_history["entries"][-1]["register"]
        if temporal_pin["quorum"] < terminal["quorum"]:
            return verdict(["temporal_quorum_below_authority_floor"])
        for aid, member in temporal_trust.items():
            expected = terminal["members"].get(aid)
            if (expected is None or member["status"] != "active"
                    or member["public_key_hex"] in terminal["revoked_keys"]
                    or any(member[k] != expected[k] for k in
                           ("public_key_hex", "organization_id", "domain_id"))):
                return verdict(["temporal_authority_not_currently_authorized"])
        keys, orgs, domains = set(), set(), set()
        for entry in history["entries"]:
            reg = entry["register"]
            keys.update(reg["revoked_keys"])
            for member in reg["members"].values():
                keys.add(member["public_key_hex"])
                orgs.add(member["organization_id"])
                domains.add(member["domain_id"])
        for member in trust.values():
            keys.add(member["public_key_hex"])
            orgs.add(member["organization_id"])
            domains.add(member["domain_id"])
        for entry in temporal_history["entries"]:
            reg = entry["register"]
            if keys.intersection(reg["revoked_keys"]):
                return verdict(["historical_temporal_key_overlap"])
            for member in reg["members"].values():
                if (member["public_key_hex"] in keys
                        or member["organization_id"] in orgs
                        or member["domain_id"] in domains):
                    return verdict(["historical_temporal_role_overlap"])
        return verdict([])
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_combined_temporal_evidence"])
