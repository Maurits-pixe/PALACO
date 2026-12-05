"""GO-20 v69: independently pinned epoch assignments for publication rounds.

Additive restriction on v68; does not yet admit retired publication witnesses.
Assignments are signed by the active quorum of the assigned register and
pinned independently. These offline claims do not establish trusted time.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape
from pr_integrated_authority_custody import assess as assess_v68

SCHEMA = "palaco.go20-epoch-bindings.v1"
STATEMENT = "palaco.go20-epoch-binding-statement.v1"


def verdict(errors, count=0):
    return {"schema": "palaco.go20-epoch-binding-verdict.v1",
            "epoch_evidence_valid": not errors, "rounds_verified": count,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "external_authority_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, external_pin):
    count = 0
    try:
        validate_shape(bindings)
        validate_shape(external_pin)
        if (type(external_pin) is not dict or set(external_pin) != {
                "bindings_sha256", "integration_pin_sha256", "minimum_epoch"}
                or not is_hex(external_pin["bindings_sha256"], 64)
                or not is_hex(external_pin["integration_pin_sha256"], 64)
                or type(external_pin["minimum_epoch"]) is not int
                or external_pin["minimum_epoch"] < 1):
            return verdict(["invalid_epoch_pin"])
        if (type(bindings) is not dict or set(bindings) != {"schema", "entries"}
                or bindings["schema"] != SCHEMA or type(bindings["entries"]) is not list
                or not 2 <= len(bindings["entries"]) <= 4):
            return verdict(["invalid_binding_envelope"])
        if (canonical_hash(bindings) != external_pin["bindings_sha256"]
                or canonical_hash(integration_pin) != external_pin["integration_pin_sha256"]):
            return verdict(["epoch_anchor_mismatch"])
        prior = assess_v68(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin)
        if (prior.get("integrated_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v68_reverification_failed"])
        if len(bindings["entries"]) != len(left["rounds"]):
            return verdict(["incomplete_epoch_coverage"])
        previous_epoch = external_pin["minimum_epoch"]
        for entry, rec in zip(bindings["entries"], left["rounds"]):
            if (type(entry) is not dict or set(entry) != {
                    "round", "epoch", "register_sha256", "round_sha256", "signatures"}
                    or type(entry["round"]) is not int or entry["round"] != rec["round"]
                    or type(entry["epoch"]) is not int
                    or not previous_epoch <= entry["epoch"] <= len(history["entries"])
                    or entry["round_sha256"] != canonical_hash(rec)
                    or type(entry["signatures"]) is not list
                    or not 2 <= len(entry["signatures"]) <= 8):
                return verdict(["invalid_round_or_epoch_binding"], count)
            reg = history["entries"][entry["epoch"]-1]["register"]
            if entry["register_sha256"] != canonical_hash(reg):
                return verdict(["epoch_register_mismatch"], count)
            evidence = rec["evidence"]
            if evidence["independent_pin"]["quorum"] < reg["quorum"]:
                return verdict(["historical_quorum_below_floor"], count)
            for wid, member in evidence["witness_trust"]["members"].items():
                expected = reg["members"].get(wid)
                if (expected is None or member["status"] != "active"
                        or member["public_key_hex"] in reg["revoked_keys"]
                        or any(member[k] != expected[k] for k in
                               ("public_key_hex", "organization_id", "domain_id"))):
                    return verdict(["witness_not_authorized_in_epoch"], count)
            seen = set()
            for sig in entry["signatures"]:
                if (type(sig) is not dict or set(sig) != {"witness_id", "signature_ed25519_hex"}
                        or type(sig["witness_id"]) is not str
                        or sig["witness_id"] not in reg["members"]
                        or sig["witness_id"] in seen
                        or not is_hex(sig["signature_ed25519_hex"], 128)):
                    return verdict(["invalid_epoch_signer"], count)
                wid = sig["witness_id"]
                statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                             "round": entry["round"], "epoch": entry["epoch"],
                             "register_sha256": entry["register_sha256"],
                             "round_sha256": entry["round_sha256"],
                             "integration_pin_sha256": external_pin["integration_pin_sha256"],
                             "witness_id": wid, "decision": "HOLD", "authorization": "DENY"}
                if verify_signature(reg["members"][wid]["public_key_hex"],
                                    sig["signature_ed25519_hex"], statement) is not None:
                    return verdict(["invalid_epoch_signature"], count)
                seen.add(wid)
            if len(seen) < reg["quorum"]:
                return verdict(["insufficient_epoch_quorum"], count)
            previous_epoch = entry["epoch"]
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_epoch_evidence"], count)
