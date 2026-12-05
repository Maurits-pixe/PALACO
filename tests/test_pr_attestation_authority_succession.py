"""GO-20 v79.1: real Ed25519 attestation authority succession regressions."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pr_audit_integrity import canonical_hash
from pr_attestation_authority_succession import assess, SCHEMA, STATEMENT, ZERO
from pr_checkpoint_observer_succession import STATEMENT as OBSERVER_STATEMENT, SCHEMA as OBSERVER_SCHEMA
from pr_temporal_authority_succession import STATEMENT as TEMPORAL_STATEMENT, SCHEMA as TEMPORAL_SCHEMA
from pr_witness_authority_succession import STATEMENT as WITNESS_STATEMENT, SCHEMA as WITNESS_SCHEMA


class AttestationSuccessionTests(unittest.TestCase):
    def setUp(self):
        self.keys = {k: Ed25519PrivateKey.generate() for k in "abcd"}
        self.members = {k: {"public_key_hex": v.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-"+k,
            "domain_id": "domain-"+k} for k, v in self.keys.items()}
        self.history = {"schema": SCHEMA, "entries": []}
        self.append("ab", [], [])
        self.append("bc", ["a"], ["a", "b"])

    def append(self, members, revoked, signers):
        entries = self.history["entries"]
        reg = {"epoch": len(entries)+1, "previous_sha256":
               canonical_hash(entries[-1]["register"]) if entries else ZERO,
               "quorum": 2, "members": {k: copy.deepcopy(self.members[k]) for k in members},
               "revoked_keys": sorted(self.members[k]["public_key_hex"] for k in revoked)}
        entries.append({"register": reg, "signatures": []})
        self.resign(signers)

    def resign(self, signers):
        entry = self.history["entries"][-1]
        reg = entry["register"]
        entry["signatures"] = []
        for k in signers:
            stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "attestor_id": k,
                    "decision": "HOLD", "authorization": "DENY"}
            entry["signatures"].append({"attestor_id": k,
                "signature_ed25519_hex": self.keys[k].sign(bytes.fromhex(canonical_hash(stmt))).hex()})

    def pin(self):
        entries = self.history["entries"]
        return {"genesis_sha256": canonical_hash(entries[0]["register"]),
                "terminal_sha256": canonical_hash(entries[-1]["register"]),
                "minimum_epoch": len(entries), "minimum_quorum": 2}

    def check(self, pin=None):
        result = assess(self.history, self.pin() if pin is None else pin)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("merge_authorized", "deployment_authorized", "external_authority_verified"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error):
        result = self.check()
        self.assertFalse(result["succession_valid"])
        self.assertIn(error, result["errors"])

    def test_valid_rotation(self):
        result = self.check()
        self.assertTrue(result["succession_valid"], result["errors"])
        self.assertEqual(result["registers_verified"], 2)

    def test_valid_second_rotation(self):
        self.append("cd", ["a", "b"], ["b", "c"])
        self.assertTrue(self.check()["succession_valid"])

    def test_removed_revocation(self):
        self.append("cd", ["b"], ["b", "c"])
        self.reject("revocation_removed")

    def test_reactivate_revoked_key(self):
        self.append("ac", ["a", "b"], ["b", "c"])
        self.reject("overlap_or_revoked_key")

    def test_removed_key_not_revoked(self):
        self.append("cd", ["a"], ["b", "c"])
        self.reject("removed_key_not_revoked")

    def test_forgery(self):
        self.history["entries"][-1]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.reject("invalid_transition_signature")

    def test_duplicate_signer(self):
        self.resign(["a", "a"])
        self.reject("invalid_transition_signer")

    def test_unknown_signer(self):
        self.resign(["b", "c"])
        self.reject("invalid_transition_signer")

    def test_missing_quorum(self):
        self.resign(["b"])
        self.reject("insufficient_predecessor_quorum")

    def test_retained_identity_change(self):
        self.history["entries"][-1]["register"]["members"]["b"]["organization_id"] = "other"
        self.resign(["a", "b"])
        self.reject("retained_key_reassigned")

    def test_shared_organization(self):
        members = self.history["entries"][-1]["register"]["members"]
        members["c"]["organization_id"] = members["b"]["organization_id"]
        self.resign(["a", "b"])
        self.reject("overlap_or_revoked_key")

    def test_quorum_downgrade(self):
        self.history["entries"][-1]["register"]["quorum"] = 1
        self.resign(["a", "b"])
        self.reject("invalid_register_or_rollback")

    def test_history_truncation(self):
        pin = self.pin()
        self.history["entries"].pop()
        self.assertIn("terminal_anchor_or_epoch_mismatch", self.check(pin)["errors"])

    def test_wrong_genesis(self):
        pin = self.pin()
        pin["genesis_sha256"] = "f"*64
        self.assertIn("invalid_genesis_anchor", self.check(pin)["errors"])

    def test_broken_link(self):
        self.history["entries"][-1]["register"]["previous_sha256"] = "f"*64
        self.resign(["a", "b"])
        self.reject("invalid_register_or_rollback")

    def test_boolean_epoch(self):
        self.history["entries"][0]["register"]["epoch"] = True
        self.reject("invalid_register_or_rollback")


    def test_witness_domain_signature_replay(self):
        entry = self.history["entries"][-1]
        reg = entry["register"]
        for sig in entry["signatures"]:
            aid = sig["attestor_id"]
            stmt = {"schema": WITNESS_STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "witness_id": aid,
                    "decision": "HOLD", "authorization": "DENY"}
            sig["signature_ed25519_hex"] = self.keys[aid].sign(
                bytes.fromhex(canonical_hash(stmt))).hex()
        self.reject("invalid_transition_signature")

    def test_wrong_envelope_domain(self):
        self.history["schema"] = WITNESS_SCHEMA
        self.reject("invalid_history")

    def test_register_capacity(self):
        reg = self.history["entries"][-1]["register"]
        for k in ("e", "f", "g", "h"):
            key = Ed25519PrivateKey.generate()
            reg["members"][k] = {
                "public_key_hex": key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
                "organization_id": "org-"+k, "domain_id": "domain-"+k}
        self.resign(["a", "b"])
        self.reject("invalid_register_or_rollback")

    def test_shared_domain(self):
        members = self.history["entries"][-1]["register"]["members"]
        members["c"]["domain_id"] = members["b"]["domain_id"]
        self.resign(["a", "b"])
        self.reject("overlap_or_revoked_key")


    def test_temporal_domain_signature_replay(self):
        entry = self.history["entries"][-1]
        reg = entry["register"]
        for sig in entry["signatures"]:
            oid = sig["attestor_id"]
            stmt = {"schema": TEMPORAL_STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "authority_id": oid,
                    "decision": "HOLD", "authorization": "DENY"}
            sig["signature_ed25519_hex"] = self.keys[oid].sign(
                bytes.fromhex(canonical_hash(stmt))).hex()
        self.reject("invalid_transition_signature")

    def test_temporal_envelope_rejected(self):
        self.history["schema"] = TEMPORAL_SCHEMA
        self.reject("invalid_history")


    def test_observer_domain_signature_replay(self):
        entry = self.history["entries"][-1]
        reg = entry["register"]
        for sig in entry["signatures"]:
            aid = sig["attestor_id"]
            stmt = {"schema": OBSERVER_STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "observer_id": aid,
                    "decision": "HOLD", "authorization": "DENY"}
            sig["signature_ed25519_hex"] = self.keys[aid].sign(
                bytes.fromhex(canonical_hash(stmt))).hex()
        self.reject("invalid_transition_signature")

    def test_observer_envelope_rejected(self):
        self.history["schema"] = OBSERVER_SCHEMA
        self.reject("invalid_history")


if __name__ == "__main__":
    unittest.main()
