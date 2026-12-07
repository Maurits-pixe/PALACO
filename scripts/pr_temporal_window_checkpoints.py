"""GO-20 v74: independently witnessed temporal window checkpoint views.

Offline comparison of two complete views against external pins. No claim
of global non-equivocation, independently established UTC, or release authority.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape
from pr_temporal_authority_windows import assess as assess_v73

SCHEMA = "palaco.go20-temporal-window-checkpoints.v1"
STATEMENT = "palaco.go20-temporal-window-checkpoint-statement.v1"
ZERO = "0" * 64


def verdict(errors, count=0):
    return {"schema": "palaco.go20-temporal-window-checkpoints-verdict.v1",
            "checkpoint_evidence_valid": not errors, "epochs_verified": count,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "global_non_equivocation_verified": False,
            "external_authority_verified": False, "merge_authorized": False,
            "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin, windows, window_pin,
           checkpoint_left, checkpoint_right, observers, checkpoint_pin):
    count = 0
    try:
        for obj in (checkpoint_left, checkpoint_right, observers, checkpoint_pin):
            validate_shape(obj)
        fields = {"left_sha256", "right_sha256", "observers_sha256",
                  "window_pin_sha256", "terminal_sha256", "minimum_epoch", "quorum"}
        if (type(checkpoint_pin) is not dict or set(checkpoint_pin) != fields
                or not all(is_hex(checkpoint_pin[k], 64) for k in
                           fields - {"minimum_epoch", "quorum"})
                or type(checkpoint_pin["minimum_epoch"]) is not int
                or not 1 <= checkpoint_pin["minimum_epoch"] <= 64
                or type(checkpoint_pin["quorum"]) is not int
                or not 2 <= checkpoint_pin["quorum"] <= 5):
            return verdict(["invalid_checkpoint_pin"])
        for field, obj in (("left_sha256", checkpoint_left),
                           ("right_sha256", checkpoint_right),
                           ("observers_sha256", observers),
                           ("window_pin_sha256", window_pin)):
            if canonical_hash(obj) != checkpoint_pin[field]:
                return verdict(["checkpoint_anchor_mismatch:" + field])
        prior = assess_v73(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin,
                           windows, window_pin)
        if (prior.get("window_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v73_reverification_failed"])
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
        if (type(observers) is not dict
                or not checkpoint_pin["quorum"] <= len(observers) <= 5):
            return verdict(["invalid_observer_register"])
        for oid, member in observers.items():
            if (not oid or type(member) is not dict or set(member) != {
                    "public_key_hex", "organization_id", "domain_id", "status"}
                    or not is_hex(member["public_key_hex"], 64)
                    or member["status"] != "active"
                    or any(type(member[k]) is not str or not member[k]
                           for k in ("organization_id", "domain_id"))):
                return verdict(["invalid_checkpoint_observer"])
            key, org, domain = (member[k] for k in
                                ("public_key_hex", "organization_id", "domain_id"))
            if key in keys or org in orgs or domain in domains:
                return verdict(["checkpoint_observer_role_overlap"])
            keys.add(key)
            orgs.add(org)
            domains.add(domain)
        verified = []
        for view in (checkpoint_left, checkpoint_right):
            if (type(view) is not dict or set(view) != {"schema", "entries"}
                    or view["schema"] != SCHEMA or type(view["entries"]) is not list
                    or len(view["entries"]) != len(windows["entries"])):
                return verdict(["incomplete_checkpoint_view"])
            previous, chain = ZERO, []
            for index, record in enumerate(view["entries"], start=1):
                if (type(record) is not dict or set(record) != {"checkpoint", "signatures"}
                        or type(record["checkpoint"]) is not dict
                        or type(record["signatures"]) is not list
                        or not checkpoint_pin["quorum"] <= len(record["signatures"]) <= 5):
                    return verdict(["invalid_checkpoint_record"])
                cp = record["checkpoint"]
                if (set(cp) != {"epoch", "previous_sha256", "window_sha256",
                                "register_sha256"}
                        or type(cp["epoch"]) is not int or cp["epoch"] != index
                        or cp["previous_sha256"] != previous
                        or not is_hex(cp["window_sha256"], 64)
                        or not is_hex(cp["register_sha256"], 64)):
                    return verdict(["invalid_checkpoint_chain"])
                digest = canonical_hash(cp)
                seen = set()
                for sig in record["signatures"]:
                    if (type(sig) is not dict or set(sig) != {
                            "observer_id", "signature_ed25519_hex"}
                            or type(sig["observer_id"]) is not str
                            or sig["observer_id"] not in observers
                            or sig["observer_id"] in seen
                            or not is_hex(sig["signature_ed25519_hex"], 128)):
                        return verdict(["invalid_checkpoint_signer"])
                    oid = sig["observer_id"]
                    statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                                 "epoch": index, "checkpoint_sha256": digest,
                                 "window_pin_sha256": checkpoint_pin["window_pin_sha256"],
                                 "observers_sha256": checkpoint_pin["observers_sha256"],
                                 "quorum": checkpoint_pin["quorum"], "observer_id": oid,
                                 "decision": "HOLD", "authorization": "DENY"}
                    if verify_signature(observers[oid]["public_key_hex"],
                                        sig["signature_ed25519_hex"], statement) is not None:
                        return verdict(["invalid_checkpoint_signature"])
                    seen.add(oid)
                chain.append(cp)
                previous = digest
            verified.append((chain, previous))
        if verified[0] != verified[1]:
            return verdict(["conflicting_signed_checkpoint_views"])
        if verified[0][1] != checkpoint_pin["terminal_sha256"]:
            return verdict(["checkpoint_terminal_mismatch"])
        if len(verified[0][0]) < checkpoint_pin["minimum_epoch"]:
            return verdict(["checkpoint_epoch_rollback"])
        for cp, window in zip(verified[0][0], windows["entries"]):
            if (cp["window_sha256"] != canonical_hash(window)
                    or cp["register_sha256"] != window["register_sha256"]):
                return verdict(["checkpoint_window_binding_mismatch"], count)
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_checkpoint_evidence"], count)
