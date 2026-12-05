"""GO-20 v76: integrate checkpoint observer succession with v74 evidence.

Conservative policy: all checkpoint observers must remain active in the
terminal observer register. Historical separation includes retired keys.
No independently established UTC, global non-equivocation or release authority.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_temporal_window_checkpoints import assess as assess_v74
from pr_checkpoint_observer_succession import assess as assess_v75


def verdict(errors):
    return {"schema": "palaco.go20-integrated-observer-succession-verdict.v1",
            "integrated_observer_evidence_valid": not errors,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "global_non_equivocation_verified": False,
            "external_authority_verified": False, "merge_authorized": False,
            "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin, windows, window_pin,
           checkpoint_left, checkpoint_right, observers, checkpoint_pin,
           observer_history, observer_succession_pin, observer_pin):
    try:
        validate_shape(observer_pin)
        fields = {"observer_history_sha256", "observer_succession_pin_sha256",
                  "checkpoint_pin_sha256", "window_pin_sha256"}
        if (type(observer_pin) is not dict or set(observer_pin) != fields
                or not all(is_hex(value, 64) for value in observer_pin.values())):
            return verdict(["invalid_integrated_observer_pin"])
        succession = assess_v75(observer_history, observer_succession_pin)
        if (succession.get("succession_valid") is not True
                or succession.get("decision") != "HOLD"
                or succession.get("authorization") != "DENY"):
            return verdict(["v75_reverification_failed"])
        prior = assess_v74(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin,
                           windows, window_pin, checkpoint_left, checkpoint_right,
                           observers, checkpoint_pin)
        if (prior.get("checkpoint_evidence_valid") is not True
                or prior.get("decision") != "HOLD"
                or prior.get("authorization") != "DENY"):
            return verdict(["v74_reverification_failed"])
        for field, obj in (
                ("observer_history_sha256", observer_history),
                ("observer_succession_pin_sha256", observer_succession_pin),
                ("checkpoint_pin_sha256", checkpoint_pin),
                ("window_pin_sha256", window_pin)):
            if canonical_hash(obj) != observer_pin[field]:
                return verdict(["integrated_observer_anchor_mismatch:" + field])
        terminal = observer_history["entries"][-1]["register"]
        if checkpoint_pin["quorum"] < terminal["quorum"]:
            return verdict(["checkpoint_quorum_below_observer_floor"])
        for oid, member in observers.items():
            expected = terminal["members"].get(oid)
            if (expected is None or member["status"] != "active"
                    or member["public_key_hex"] in terminal["revoked_keys"]
                    or any(member[k] != expected[k] for k in
                           ("public_key_hex", "organization_id", "domain_id"))):
                return verdict(["checkpoint_observer_not_currently_authorized"])
        keys, orgs, domains = set(), set(), set()
        for register_history in (history, temporal_history):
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
        for entry in observer_history["entries"]:
            reg = entry["register"]
            if keys.intersection(reg["revoked_keys"]):
                return verdict(["historical_observer_key_overlap"])
            for member in reg["members"].values():
                if (member["public_key_hex"] in keys
                        or member["organization_id"] in orgs
                        or member["domain_id"] in domains):
                    return verdict(["historical_observer_role_overlap"])
        return verdict([])
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_integrated_observer_evidence"])
