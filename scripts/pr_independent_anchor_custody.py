#!/usr/bin/env python3
"""GO-20 v66: independently signed custody of a verified v65 history.

Offline evidence only. Trust and its expected digest must arrive independently.
No claim of physical custody, organizational independence or release authority.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_attestation_chain import verify_signature
from pr_governance_hardening import validate_shape
from pr_publication_continuity import assess as assess_v65

SCHEMA = "palaco.go20-anchor-custody.v1"
STATEMENT = "palaco.go20-anchor-custody-statement.v1"


def verdict(errors, count=0):
    return {"schema": "palaco.go20-anchor-custody-verdict.v1",
            "custody_evidence_valid": not errors, "receipts_verified": count,
            "errors": sorted(set(errors)), "decision": "HOLD",
            "authorization": "DENY", "physical_custody_verified": False,
            "merge_authorized": False, "deployment_authorized": False}


def assess(left, left_pin, right, right_pin, head, receipts, trust, pin):
    try:
        for obj in (receipts, trust, pin):
            validate_shape(obj)
        if (type(pin) is not dict or set(pin) != {
                "trust_sha256", "history_sha256", "minimum_round", "quorum"}
                or not is_hex(pin["trust_sha256"], 64)
                or not is_hex(pin["history_sha256"], 64)
                or type(pin["minimum_round"]) is not int or pin["minimum_round"] < 2
                or type(pin["quorum"]) is not int or not 2 <= pin["quorum"] <= 5):
            return verdict(["invalid_custody_pin"])
        if (type(trust) is not dict or not 2 <= len(trust) <= 5
                or canonical_hash(trust) != pin["trust_sha256"]):
            return verdict(["invalid_external_custody_trust"])
        if (type(receipts) is not dict or set(receipts) != {"schema", "entries"}
                or receipts["schema"] != SCHEMA or type(receipts["entries"]) is not list
                or not pin["quorum"] <= len(receipts["entries"]) <= 5):
            return verdict(["invalid_receipt_envelope"])
        prior = assess_v65(left, left_pin, right, right_pin, head)
        if (prior.get("publication_evidence_valid") is not True
                or prior.get("decision") != "HOLD" or prior.get("authorization") != "DENY"):
            return verdict(["v65_reverification_failed"])
        if (canonical_hash(left) != pin["history_sha256"]
                or left_pin["last_round"] < pin["minimum_round"]):
            return verdict(["custody_history_pin_mismatch"])
        witness_keys = set()
        for rec in left["rounds"]:
            for member in rec["evidence"]["witness_trust"]["members"].values():
                witness_keys.add(member["public_key_hex"])
        keys, orgs, domains = set(), set(), set()
        for cid, member in trust.items():
            if (not cid or type(member) is not dict or set(member) != {
                    "public_key_hex", "organization_id", "domain_id", "status"}
                    or not is_hex(member["public_key_hex"], 64)
                    or member["status"] not in ("active", "revoked")
                    or any(type(member[k]) is not str or not member[k]
                           for k in ("organization_id", "domain_id"))):
                return verdict(["invalid_custodian"])
            key, org, domain = (member[k] for k in
                                ("public_key_hex", "organization_id", "domain_id"))
            if key in keys or key in witness_keys or org in orgs or domain in domains:
                return verdict(["overlapping_custody_roles"])
            keys.add(key)
            orgs.add(org)
            domains.add(domain)
        seen = set()
        count = 0
        for item in receipts["entries"]:
            if (type(item) is not dict or set(item) != {"custodian_id", "signature_ed25519_hex"}
                    or type(item["custodian_id"]) is not str
                    or item["custodian_id"] not in trust or item["custodian_id"] in seen
                    or not is_hex(item["signature_ed25519_hex"], 128)):
                return verdict(["invalid_or_duplicate_receipt"], count)
            cid = item["custodian_id"]
            seen.add(cid)
            member = trust[cid]
            if member["status"] != "active":
                return verdict(["revoked_custodian"], count)
            statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                         "custodian_id": cid, "history_sha256": pin["history_sha256"],
                         "trust_sha256": pin["trust_sha256"],
                         "head_sha256": canonical_hash(head),
                         "left_pin_sha256": canonical_hash(left_pin),
                         "right_pin_sha256": canonical_hash(right_pin),
                         "last_round": left_pin["last_round"],
                         "quorum": pin["quorum"], "minimum_round": pin["minimum_round"],
                         "decision": "HOLD", "authorization": "DENY"}
            if verify_signature(member["public_key_hex"], item["signature_ed25519_hex"], statement) is not None:
                return verdict(["invalid_custody_signature"], count)
            count += 1
        return verdict([], count)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_custody_evidence"])
