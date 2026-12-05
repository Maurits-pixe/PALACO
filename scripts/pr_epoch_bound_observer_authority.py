"""GO-20 v77: epoch-bound checkpoint observer authority.

Additive restriction on v76. Both checkpoint views and every observer
signature are bound to an externally pinned, monotone epoch assignment.
This establishes register membership, not the actual time of signing.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_attestation_chain import verify_signature
from pr_integrated_observer_succession import assess as assess_v76

SCHEMA = "palaco.go20-observer-epoch-bindings.v1"
STATEMENT = "palaco.go20-observer-epoch-binding-statement.v1"


def verdict(errors, count=0):
    return {"schema": "palaco.go20-observer-epoch-bindings-verdict.v1",
            "observer_epoch_evidence_valid": not errors,
            "checkpoints_verified": count, "errors": errors,
            "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "global_non_equivocation_verified": False,
            "external_authority_verified": False, "merge_authorized": False,
            "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin, windows, window_pin,
           checkpoint_left, checkpoint_right, observers, checkpoint_pin,
           observer_history, observer_succession_pin, observer_pin,
           epoch_bindings, observer_epoch_pin):
    count = 0
    try:
        validate_shape(epoch_bindings)
        validate_shape(observer_epoch_pin)
        if (type(observer_epoch_pin) is not dict or set(observer_epoch_pin) != {
                "bindings_sha256", "observer_pin_sha256", "minimum_epoch"}
                or not all(is_hex(observer_epoch_pin[k], 64) for k in
                           ("bindings_sha256", "observer_pin_sha256"))
                or type(observer_epoch_pin["minimum_epoch"]) is not int
                or not 1 <= observer_epoch_pin["minimum_epoch"] <= 64):
            return verdict(["invalid_observer_epoch_pin"])
        if (type(epoch_bindings) is not dict or set(epoch_bindings) != {"schema", "entries"}
                or epoch_bindings["schema"] != SCHEMA
                or type(epoch_bindings["entries"]) is not list
                or not 1 <= len(epoch_bindings["entries"]) <= 64):
            return verdict(["invalid_observer_epoch_envelope"])
        if (canonical_hash(epoch_bindings) != observer_epoch_pin["bindings_sha256"]
                or canonical_hash(observer_pin) != observer_epoch_pin["observer_pin_sha256"]):
            return verdict(["observer_epoch_anchor_mismatch"])
        prior = assess_v76(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin,
                           windows, window_pin, checkpoint_left, checkpoint_right,
                           observers, checkpoint_pin, observer_history,
                           observer_succession_pin, observer_pin)
        if (prior.get("integrated_observer_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v76_reverification_failed"])
        entries = epoch_bindings["entries"]
        if len(entries) != len(checkpoint_left["entries"]):
            return verdict(["incomplete_observer_epoch_coverage"])
        previous_epoch = observer_epoch_pin["minimum_epoch"]
        for index, (binding, lrec, rrec) in enumerate(zip(
                entries, checkpoint_left["entries"], checkpoint_right["entries"]), start=1):
            if (type(binding) is not dict or set(binding) != {
                    "checkpoint_epoch", "observer_epoch", "register_sha256",
                    "left_record_sha256", "right_record_sha256", "signatures"}
                    or type(binding["checkpoint_epoch"]) is not int
                    or binding["checkpoint_epoch"] != index
                    or type(binding["observer_epoch"]) is not int
                    or not previous_epoch <= binding["observer_epoch"] <= len(observer_history["entries"])
                    or binding["left_record_sha256"] != canonical_hash(lrec)
                    or binding["right_record_sha256"] != canonical_hash(rrec)
                    or type(binding["signatures"]) is not list):
                return verdict(["invalid_observer_epoch_binding"], count)
            epoch = binding["observer_epoch"]
            reg = observer_history["entries"][epoch-1]["register"]
            if binding["register_sha256"] != canonical_hash(reg):
                return verdict(["observer_epoch_register_mismatch"], count)
            if checkpoint_pin["quorum"] < reg["quorum"]:
                return verdict(["observer_epoch_quorum_below_floor"], count)
            for record in (lrec, rrec):
                for sig in record["signatures"]:
                    oid = sig["observer_id"]
                    member = observers[oid]
                    expected = reg["members"].get(oid)
                    if (expected is None or member["public_key_hex"] in reg["revoked_keys"]
                            or any(member[k] != expected[k] for k in
                                   ("public_key_hex", "organization_id", "domain_id"))):
                        return verdict(["checkpoint_signer_not_authorized_in_epoch"], count)
            if not checkpoint_pin["quorum"] <= len(binding["signatures"]) <= 5:
                return verdict(["invalid_observer_epoch_quorum"], count)
            seen = set()
            for sig in binding["signatures"]:
                if (type(sig) is not dict or set(sig) != {"observer_id", "signature_ed25519_hex"}
                        or type(sig["observer_id"]) is not str
                        or sig["observer_id"] not in reg["members"]
                        or sig["observer_id"] not in observers
                        or sig["observer_id"] in seen
                        or not is_hex(sig["signature_ed25519_hex"], 128)):
                    return verdict(["invalid_observer_epoch_signer"], count)
                oid = sig["observer_id"]
                member = observers[oid]
                expected = reg["members"][oid]
                if (expected["public_key_hex"] in reg["revoked_keys"]
                        or any(member[k] != expected[k] for k in
                               ("public_key_hex", "organization_id", "domain_id"))):
                    return verdict(["epoch_binding_signer_identity_mismatch"], count)
                statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                             "checkpoint_epoch": index, "observer_epoch": epoch,
                             "register_sha256": binding["register_sha256"],
                             "left_record_sha256": binding["left_record_sha256"],
                             "right_record_sha256": binding["right_record_sha256"],
                             "observer_pin_sha256": observer_epoch_pin["observer_pin_sha256"],
                             "minimum_epoch": observer_epoch_pin["minimum_epoch"],
                             "observer_id": oid, "decision": "HOLD", "authorization": "DENY"}
                if verify_signature(expected["public_key_hex"],
                                    sig["signature_ed25519_hex"], statement) is not None:
                    return verdict(["invalid_observer_epoch_signature"], count)
                seen.add(oid)
            previous_epoch = epoch
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_observer_epoch_evidence"], count)
