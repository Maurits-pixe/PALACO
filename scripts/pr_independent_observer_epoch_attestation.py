"""GO-20 v78: independent attestations of observer epoch assignments.

Two fully signed views must agree and match the v77 binding history.
Attestors are separated from all known historical authority roles.
Offline evidence does not establish actual signing time or global consensus.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_attestation_chain import verify_signature
from pr_epoch_bound_observer_authority import assess as assess_v77

SCHEMA = "palaco.go20-observer-epoch-attestations.v1"
STATEMENT = "palaco.go20-observer-epoch-attestation-statement.v1"
ZERO = "0" * 64


def verdict(errors, count=0):
    return {"schema": "palaco.go20-observer-epoch-attestation-verdict.v1",
            "epoch_attestation_valid": not errors, "checkpoints_verified": count,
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
           epoch_bindings, observer_epoch_pin, view_a, view_b, attestors, pin):
    count = 0
    try:
        for obj in (view_a, view_b, attestors, pin):
            validate_shape(obj)
        fields = {"view_a_sha256", "view_b_sha256", "attestors_sha256",
                  "observer_epoch_pin_sha256", "terminal_sha256", "minimum_checkpoint", "quorum"}
        if (type(pin) is not dict or set(pin) != fields
                or not all(is_hex(pin[k], 64) for k in fields - {"minimum_checkpoint", "quorum"})
                or type(pin["minimum_checkpoint"]) is not int
                or not 1 <= pin["minimum_checkpoint"] <= 64
                or type(pin["quorum"]) is not int or not 2 <= pin["quorum"] <= 5):
            return verdict(["invalid_attestation_pin"])
        for field, obj in (("view_a_sha256", view_a), ("view_b_sha256", view_b),
                           ("attestors_sha256", attestors),
                           ("observer_epoch_pin_sha256", observer_epoch_pin)):
            if canonical_hash(obj) != pin[field]:
                return verdict(["attestation_anchor_mismatch:" + field])
        prior = assess_v77(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin,
                           windows, window_pin, checkpoint_left, checkpoint_right,
                           observers, checkpoint_pin, observer_history,
                           observer_succession_pin, observer_pin, epoch_bindings,
                           observer_epoch_pin)
        if (prior.get("observer_epoch_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v77_reverification_failed"])
        keys, orgs, domains = set(), set(), set()
        for h in (history, temporal_history, observer_history):
            for entry in h["entries"]:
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
        if type(attestors) is not dict or not pin["quorum"] <= len(attestors) <= 5:
            return verdict(["invalid_attestor_register"])
        for aid, member in attestors.items():
            if (not aid or type(member) is not dict or set(member) != {
                    "public_key_hex", "organization_id", "domain_id", "status"}
                    or not is_hex(member["public_key_hex"], 64)
                    or member["status"] != "active"
                    or any(type(member[k]) is not str or not member[k]
                           for k in ("organization_id", "domain_id"))):
                return verdict(["invalid_attestor"])
            key, org, domain = (member[k] for k in
                                ("public_key_hex", "organization_id", "domain_id"))
            if key in keys or org in orgs or domain in domains:
                return verdict(["attestor_role_overlap"])
            keys.add(key)
            orgs.add(org)
            domains.add(domain)
        verified = []
        for view in (view_a, view_b):
            if (type(view) is not dict or set(view) != {"schema", "entries"}
                    or view["schema"] != SCHEMA or type(view["entries"]) is not list
                    or len(view["entries"]) != len(epoch_bindings["entries"])):
                return verdict(["incomplete_attestation_view"])
            chain, previous = [], ZERO
            for index, record in enumerate(view["entries"], start=1):
                if (type(record) is not dict or set(record) != {"attestation", "signatures"}
                        or type(record["attestation"]) is not dict
                        or type(record["signatures"]) is not list
                        or not pin["quorum"] <= len(record["signatures"]) <= 5):
                    return verdict(["invalid_attestation_record"])
                a = record["attestation"]
                if (set(a) != {"checkpoint_epoch", "observer_epoch", "register_sha256",
                                "binding_sha256", "previous_sha256"}
                        or type(a["checkpoint_epoch"]) is not int or a["checkpoint_epoch"] != index
                        or type(a["observer_epoch"]) is not int
                        or not 1 <= a["observer_epoch"] <= len(observer_history["entries"])
                        or a["previous_sha256"] != previous
                        or not is_hex(a["register_sha256"], 64)
                        or not is_hex(a["binding_sha256"], 64)):
                    return verdict(["invalid_attestation_chain"])
                digest = canonical_hash(a)
                seen = set()
                for sig in record["signatures"]:
                    if (type(sig) is not dict or set(sig) != {"attestor_id", "signature_ed25519_hex"}
                            or type(sig["attestor_id"]) is not str
                            or sig["attestor_id"] not in attestors or sig["attestor_id"] in seen
                            or not is_hex(sig["signature_ed25519_hex"], 128)):
                        return verdict(["invalid_attestation_signer"])
                    aid = sig["attestor_id"]
                    statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                                 "checkpoint_epoch": index, "attestation_sha256": digest,
                                 "observer_epoch_pin_sha256": pin["observer_epoch_pin_sha256"],
                                 "attestors_sha256": pin["attestors_sha256"],
                                 "quorum": pin["quorum"], "attestor_id": aid,
                                 "decision": "HOLD", "authorization": "DENY"}
                    if verify_signature(attestors[aid]["public_key_hex"],
                                        sig["signature_ed25519_hex"], statement) is not None:
                        return verdict(["invalid_attestation_signature"])
                    seen.add(aid)
                chain.append(a)
                previous = digest
            verified.append((chain, previous))
        if verified[0] != verified[1]:
            return verdict(["conflicting_signed_attestation_views"])
        if verified[0][1] != pin["terminal_sha256"]:
            return verdict(["attestation_terminal_mismatch"])
        if len(verified[0][0]) < pin["minimum_checkpoint"]:
            return verdict(["attestation_checkpoint_rollback"])
        for a, binding in zip(verified[0][0], epoch_bindings["entries"]):
            if (a["observer_epoch"] != binding["observer_epoch"]
                    or a["register_sha256"] != binding["register_sha256"]
                    or a["binding_sha256"] != canonical_hash(binding)):
                return verdict(["attestation_binding_mismatch"], count)
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_epoch_attestation"], count)
