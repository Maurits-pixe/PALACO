"""GO-20 v70: independently pinned, signed temporal claims.

Offline evidence, not proof of actual UTC time or RFC 3161 validation.
Every epoch binding requires a quorum of separate temporal authorities.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape
from pr_epoch_bound_witness_authority import assess as assess_v69

SCHEMA = "palaco.go20-temporal-claims.v1"
STATEMENT = "palaco.go20-temporal-statement.v1"


def verdict(errors, count=0):
    return {"schema": "palaco.go20-temporal-verdict.v1",
            "temporal_evidence_valid": not errors, "rounds_verified": count,
            "errors": errors, "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "external_authority_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, custody_pin,
           history, succession_pin, integration_pin, bindings, epoch_pin,
           claims, temporal_trust, temporal_pin):
    count = 0
    try:
        for obj in (claims, temporal_trust, temporal_pin, epoch_pin):
            validate_shape(obj)
        if (type(temporal_pin) is not dict or set(temporal_pin) != {
                "claims_sha256", "trust_sha256", "epoch_pin_sha256",
                "minimum_unix", "maximum_unix", "quorum"}
                or not all(is_hex(temporal_pin[k], 64) for k in
                           ("claims_sha256", "trust_sha256", "epoch_pin_sha256"))
                or any(type(temporal_pin[k]) is not int for k in
                       ("minimum_unix", "maximum_unix", "quorum"))
                or not 0 <= temporal_pin["minimum_unix"] <= temporal_pin["maximum_unix"] <= 253402300799
                or not 2 <= temporal_pin["quorum"] <= 5):
            return verdict(["invalid_temporal_pin"])
        if (type(claims) is not dict or set(claims) != {"schema", "entries"}
                or claims["schema"] != SCHEMA or type(claims["entries"]) is not list
                or not 2 <= len(claims["entries"]) <= 4
                or type(temporal_trust) is not dict
                or not temporal_pin["quorum"] <= len(temporal_trust) <= 5):
            return verdict(["invalid_temporal_envelope"])
        for field, obj in (("claims_sha256", claims), ("trust_sha256", temporal_trust),
                           ("epoch_pin_sha256", epoch_pin)):
            if canonical_hash(obj) != temporal_pin[field]:
                return verdict(["temporal_anchor_mismatch:" + field])
        prior = assess_v69(left, left_pin, right, right_pin, head, receipts, trust,
                           custody_pin, history, succession_pin, integration_pin,
                           bindings, epoch_pin)
        if (prior.get("epoch_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v69_reverification_failed"])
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
        for aid, member in temporal_trust.items():
            if (not aid or type(member) is not dict or set(member) != {
                    "public_key_hex", "organization_id", "domain_id", "status"}
                    or not is_hex(member["public_key_hex"], 64)
                    or member["status"] != "active"
                    or any(type(member[k]) is not str or not member[k]
                           for k in ("organization_id", "domain_id"))):
                return verdict(["invalid_temporal_authority"])
            key, org, domain = (member[k] for k in
                                ("public_key_hex", "organization_id", "domain_id"))
            if key in keys or org in orgs or domain in domains:
                return verdict(["temporal_role_overlap"])
            keys.add(key)
            orgs.add(org)
            domains.add(domain)
        if len(claims["entries"]) != len(bindings["entries"]):
            return verdict(["incomplete_temporal_coverage"])
        previous = temporal_pin["minimum_unix"]
        for claim, binding in zip(claims["entries"], bindings["entries"]):
            if (type(claim) is not dict or set(claim) != {
                    "round", "binding_sha256", "observed_unix", "signatures"}
                    or type(claim["round"]) is not int or claim["round"] != binding["round"]
                    or claim["binding_sha256"] != canonical_hash(binding)
                    or type(claim["observed_unix"]) is not int
                    or not previous <= claim["observed_unix"] <= temporal_pin["maximum_unix"]
                    or type(claim["signatures"]) is not list
                    or not temporal_pin["quorum"] <= len(claim["signatures"]) <= 5):
                return verdict(["invalid_temporal_claim"], count)
            seen = set()
            for sig in claim["signatures"]:
                if (type(sig) is not dict or set(sig) != {"authority_id", "signature_ed25519_hex"}
                        or type(sig["authority_id"]) is not str
                        or sig["authority_id"] not in temporal_trust
                        or sig["authority_id"] in seen
                        or not is_hex(sig["signature_ed25519_hex"], 128)):
                    return verdict(["invalid_temporal_signer"], count)
                aid = sig["authority_id"]
                statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                             "round": claim["round"], "binding_sha256": claim["binding_sha256"],
                             "observed_unix": claim["observed_unix"],
                             "epoch_pin_sha256": temporal_pin["epoch_pin_sha256"],
                             "trust_sha256": temporal_pin["trust_sha256"],
                             "minimum_unix": temporal_pin["minimum_unix"],
                             "maximum_unix": temporal_pin["maximum_unix"],
                             "quorum": temporal_pin["quorum"], "authority_id": aid,
                             "decision": "HOLD", "authorization": "DENY"}
                if verify_signature(temporal_trust[aid]["public_key_hex"],
                                    sig["signature_ed25519_hex"], statement) is not None:
                    return verdict(["invalid_temporal_signature"], count)
                seen.add(aid)
            previous = claim["observed_unix"]
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_temporal_evidence"], count)
