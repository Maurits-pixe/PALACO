"""GO-20 v80: integrate attestation succession with independent epoch evidence.

Additive restriction: attestors must remain active in the terminal register.
Historical role separation includes revoked keys. No release authorization,
trusted UTC or global non-equivocation is established by offline evidence.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_independent_observer_epoch_attestation import assess as assess_v78
from pr_attestation_authority_succession import assess as assess_v79


def verdict(errors):
    return {"schema": "palaco.go20-integrated-attestation-succession-verdict.v1",
            "integrated_attestation_evidence_valid": not errors,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "global_non_equivocation_verified": False,
            "external_authority_verified": False, "merge_authorized": False,
            "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin, windows, window_pin,
           checkpoint_left, checkpoint_right, observers, checkpoint_pin,
           observer_history, observer_succession_pin, observer_pin,
           epoch_bindings, observer_epoch_pin, view_a, view_b, attestors, pin,
           attestation_history, attestation_succession_pin, authority_pin):
    try:
        validate_shape(authority_pin)
        fields = {"attestation_history_sha256", "attestation_succession_pin_sha256",
                  "attestation_pin_sha256", "observer_epoch_pin_sha256"}
        if (type(authority_pin) is not dict or set(authority_pin) != fields
                or not all(is_hex(value, 64) for value in authority_pin.values())):
            return verdict(["invalid_integrated_attestation_pin"])
        for field, obj in (
                ("attestation_history_sha256", attestation_history),
                ("attestation_succession_pin_sha256", attestation_succession_pin),
                ("attestation_pin_sha256", pin),
                ("observer_epoch_pin_sha256", observer_epoch_pin)):
            if canonical_hash(obj) != authority_pin[field]:
                return verdict(["integrated_attestation_anchor_mismatch:" + field])
        succession = assess_v79(attestation_history, attestation_succession_pin)
        if (succession.get("succession_valid") is not True
                or succession.get("decision") != "HOLD"
                or succession.get("authorization") != "DENY"):
            return verdict(["v79_reverification_failed"])
        prior = assess_v78(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin,
                           windows, window_pin, checkpoint_left, checkpoint_right,
                           observers, checkpoint_pin, observer_history,
                           observer_succession_pin, observer_pin, epoch_bindings,
                           observer_epoch_pin, view_a, view_b, attestors, pin)
        if (prior.get("epoch_attestation_valid") is not True
                or prior.get("decision") != "HOLD"
                or prior.get("authorization") != "DENY"):
            return verdict(["v78_reverification_failed"])
        terminal = attestation_history["entries"][-1]["register"]
        if pin["quorum"] < terminal["quorum"]:
            return verdict(["attestation_quorum_below_authority_floor"])
        for aid, member in attestors.items():
            expected = terminal["members"].get(aid)
            if (expected is None or member["status"] != "active"
                    or member["public_key_hex"] in terminal["revoked_keys"]
                    or any(member[k] != expected[k] for k in
                           ("public_key_hex", "organization_id", "domain_id"))):
                return verdict(["attestor_not_currently_authorized"])
        keys, orgs, domains = set(), set(), set()
        for register_history in (history, temporal_history, observer_history):
            for entry in register_history["entries"]:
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
        for entry in attestation_history["entries"]:
            reg = entry["register"]
            if keys.intersection(reg["revoked_keys"]):
                return verdict(["historical_attestor_key_overlap"])
            for member in reg["members"].values():
                if (member["public_key_hex"] in keys
                        or member["organization_id"] in orgs
                        or member["domain_id"] in domains):
                    return verdict(["historical_attestor_role_overlap"])
        return verdict([])
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_integrated_attestation_evidence"])
