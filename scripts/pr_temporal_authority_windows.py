"""GO-20 v73: externally pinned temporal authority windows.

Additive restriction on v72; no admission of retired temporal signers.
Window bounds are policy inputs, not independently established UTC facts.
Each window is signed by the active quorum of its corresponding register.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape
from pr_integrated_temporal_succession import assess as assess_v72

SCHEMA = "palaco.go20-temporal-authority-windows.v1"
STATEMENT = "palaco.go20-temporal-authority-window-statement.v1"
MAX_UNIX = 253402300799


def verdict(errors, count=0):
    return {"schema": "palaco.go20-temporal-authority-windows-verdict.v1",
            "window_evidence_valid": not errors, "rounds_verified": count,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "external_authority_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin, temporal_history,
           temporal_succession_pin, combined_pin, windows, window_pin):
    count = 0
    try:
        validate_shape(windows)
        validate_shape(window_pin)
        if (type(window_pin) is not dict or set(window_pin) != {
                "windows_sha256", "combined_pin_sha256", "minimum_epoch"}
                or not is_hex(window_pin["windows_sha256"], 64)
                or not is_hex(window_pin["combined_pin_sha256"], 64)
                or type(window_pin["minimum_epoch"]) is not int
                or window_pin["minimum_epoch"] < 1):
            return verdict(["invalid_window_pin"])
        if (type(windows) is not dict or set(windows) != {"schema", "entries"}
                or windows["schema"] != SCHEMA or type(windows["entries"]) is not list
                or not 1 <= len(windows["entries"]) <= 64):
            return verdict(["invalid_window_envelope"])
        if (canonical_hash(windows) != window_pin["windows_sha256"]
                or canonical_hash(combined_pin) != window_pin["combined_pin_sha256"]):
            return verdict(["window_anchor_mismatch"])
        prior = assess_v72(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin, claims, temporal_trust, temporal_pin,
                           temporal_history, temporal_succession_pin, combined_pin)
        if (prior.get("integrated_temporal_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v72_reverification_failed"])
        if len(windows["entries"]) != len(temporal_history["entries"]):
            return verdict(["incomplete_window_coverage"])
        previous_end = -1
        for index, (window, entry) in enumerate(zip(
                windows["entries"], temporal_history["entries"]), start=1):
            reg = entry["register"]
            if (type(window) is not dict or set(window) != {
                    "epoch", "register_sha256", "start_unix", "end_unix", "signatures"}
                    or type(window["epoch"]) is not int or window["epoch"] != index
                    or window["register_sha256"] != canonical_hash(reg)
                    or type(window["start_unix"]) is not int
                    or type(window["end_unix"]) is not int
                    or not 0 <= window["start_unix"] <= window["end_unix"] <= MAX_UNIX
                    or window["start_unix"] <= previous_end
                    or type(window["signatures"]) is not list
                    or not reg["quorum"] <= len(window["signatures"]) <= 5):
                return verdict(["invalid_or_overlapping_window"])
            seen = set()
            for sig in window["signatures"]:
                if (type(sig) is not dict or set(sig) != {"authority_id", "signature_ed25519_hex"}
                        or type(sig["authority_id"]) is not str
                        or sig["authority_id"] not in reg["members"]
                        or sig["authority_id"] in seen
                        or not is_hex(sig["signature_ed25519_hex"], 128)):
                    return verdict(["invalid_window_signer"])
                aid = sig["authority_id"]
                statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                             "epoch": index, "register_sha256": window["register_sha256"],
                             "start_unix": window["start_unix"], "end_unix": window["end_unix"],
                             "combined_pin_sha256": window_pin["combined_pin_sha256"],
                             "authority_id": aid, "decision": "HOLD", "authorization": "DENY"}
                if verify_signature(reg["members"][aid]["public_key_hex"],
                                    sig["signature_ed25519_hex"], statement) is not None:
                    return verdict(["invalid_window_signature"])
                seen.add(aid)
            previous_end = window["end_unix"]
        previous_epoch = window_pin["minimum_epoch"]
        for claim in claims["entries"]:
            matches = [w for w in windows["entries"]
                       if w["start_unix"] <= claim["observed_unix"] <= w["end_unix"]]
            if len(matches) != 1 or matches[0]["epoch"] < previous_epoch:
                return verdict(["claim_outside_authorized_window"], count)
            epoch = matches[0]["epoch"]
            reg = temporal_history["entries"][epoch-1]["register"]
            if temporal_pin["quorum"] < reg["quorum"]:
                return verdict(["window_quorum_below_floor"], count)
            for sig in claim["signatures"]:
                aid = sig["authority_id"]
                expected = reg["members"].get(aid)
                member = temporal_trust[aid]
                if (expected is None or member["public_key_hex"] in reg["revoked_keys"]
                        or any(member[k] != expected[k] for k in
                               ("public_key_hex", "organization_id", "domain_id"))):
                    return verdict(["authority_not_valid_in_window"], count)
            previous_epoch = epoch
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_window_evidence"], count)
