"""GO-20 v79: offline independent attestation authority succession.

Externally pinned genesis and terminal register digests are mandatory.
Every transition requires signatures from the preceding active quorum.
Revoked keys are permanently retained. No production authority is granted.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape

SCHEMA = "palaco.go20-attestation-authority-succession.v1"
STATEMENT = "palaco.go20-attestation-authority-succession-statement.v1"
ZERO = "0" * 64


def verdict(errors, count=0):
    return {"schema": "palaco.go20-attestation-authority-succession-verdict.v1",
            "succession_valid": not errors, "registers_verified": count,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "merge_authorized": False, "deployment_authorized": False,
            "external_authority_verified": False}


def assess(history, pin):
    count = 0
    try:
        validate_shape(history)
        validate_shape(pin)
        if (type(pin) is not dict or set(pin) != {
                "genesis_sha256", "terminal_sha256", "minimum_epoch", "minimum_quorum"}
                or not all(is_hex(pin[k], 64) for k in ("genesis_sha256", "terminal_sha256"))
                or type(pin["minimum_epoch"]) is not int or pin["minimum_epoch"] < 1
                or type(pin["minimum_quorum"]) is not int or not 2 <= pin["minimum_quorum"] <= 5):
            return verdict(["invalid_external_pin"])
        if (type(history) is not dict or set(history) != {"schema", "entries"}
                or history["schema"] != SCHEMA or type(history["entries"]) is not list
                or not 1 <= len(history["entries"]) <= 64):
            return verdict(["invalid_history"])
        previous, previous_members, previous_quorum = ZERO, {}, pin["minimum_quorum"]
        retired = set()
        for i, entry in enumerate(history["entries"]):
            if (type(entry) is not dict or set(entry) != {"register", "signatures"}
                    or type(entry["register"]) is not dict or type(entry["signatures"]) is not list
                    or len(entry["signatures"]) > 5):
                return verdict(["invalid_entry"], count)
            reg = entry["register"]
            if (set(reg) != {"epoch", "previous_sha256", "quorum", "members", "revoked_keys"}
                    or type(reg["epoch"]) is not int or reg["epoch"] != i + 1
                    or reg["previous_sha256"] != previous
                    or type(reg["quorum"]) is not int or not previous_quorum <= reg["quorum"] <= 5
                    or type(reg["members"]) is not dict or not reg["quorum"] <= len(reg["members"]) <= 5
                    or type(reg["revoked_keys"]) is not list
                    or len(reg["revoked_keys"]) > 512
                    or not all(is_hex(k, 64) for k in reg["revoked_keys"])
                    or reg["revoked_keys"] != sorted(set(reg["revoked_keys"]))):
                return verdict(["invalid_register_or_rollback"], count)
            revoked = set(reg["revoked_keys"])
            if not retired <= revoked:
                return verdict(["revocation_removed"], count)
            keys, orgs, domains = set(), set(), set()
            for aid, member in reg["members"].items():
                if (not aid or type(member) is not dict or set(member) != {
                        "public_key_hex", "organization_id", "domain_id"}
                        or not is_hex(member["public_key_hex"], 64)
                        or any(type(member[k]) is not str or not member[k]
                               for k in ("organization_id", "domain_id"))):
                    return verdict(["invalid_member"], count)
                key, org, domain = (member[k] for k in ("public_key_hex", "organization_id", "domain_id"))
                if key in keys or key in revoked or org in orgs or domain in domains:
                    return verdict(["overlap_or_revoked_key"], count)
                keys.add(key)
                orgs.add(org)
                domains.add(domain)
            oldkeys = {m["public_key_hex"] for m in previous_members.values()}
            if not oldkeys - keys <= revoked:
                return verdict(["removed_key_not_revoked"], count)
            # Retained keys cannot be reassigned to a new identity or organization.
            old_by_key = {m["public_key_hex"]: (aid, m) for aid, m in previous_members.items()}
            for aid, member in reg["members"].items():
                key = member["public_key_hex"]
                if key in old_by_key and old_by_key[key] != (aid, member):
                    return verdict(["retained_key_reassigned"], count)
            digest = canonical_hash(reg)
            if i == 0:
                if digest != pin["genesis_sha256"] or entry["signatures"]:
                    return verdict(["invalid_genesis_anchor"], count)
            else:
                seen = set()
                for sig in entry["signatures"]:
                    if (type(sig) is not dict or set(sig) != {"attestor_id", "signature_ed25519_hex"}
                            or type(sig["attestor_id"]) is not str
                            or sig["attestor_id"] not in previous_members
                            or sig["attestor_id"] in seen
                            or not is_hex(sig["signature_ed25519_hex"], 128)):
                        return verdict(["invalid_transition_signer"], count)
                    aid = sig["attestor_id"]
                    statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                                 "epoch": reg["epoch"], "previous_sha256": previous,
                                 "register_sha256": digest, "attestor_id": aid,
                                 "decision": "HOLD", "authorization": "DENY"}
                    if verify_signature(previous_members[aid]["public_key_hex"],
                                        sig["signature_ed25519_hex"], statement) is not None:
                        return verdict(["invalid_transition_signature"], count)
                    seen.add(aid)
                if len(seen) < previous_quorum:
                    return verdict(["insufficient_predecessor_quorum"], count)
            count += 1
            previous, previous_members, previous_quorum, retired = digest, reg["members"], reg["quorum"], revoked
        if previous != pin["terminal_sha256"] or count < pin["minimum_epoch"]:
            return verdict(["terminal_anchor_or_epoch_mismatch"], count)
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_succession"], count)
