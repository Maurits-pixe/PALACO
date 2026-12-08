import unittest
import copy
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.pr_audit_integrity import canonical_hash
from scripts.pr_attestation_chain import digest
from scripts.pr_witness_authority_succession import SCHEMA, STATEMENT, ZERO
from scripts.pr_cross_workflow_signed import statement
from scripts.pr_cross_workflow_succession import assess_current
import test_pr_cross_workflow_signed as fixture


class CurrentWitnessTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SignedAnchorTests()
        self.f.setUp()
        members = {wid: {k: v for k, v in member.items() if k != "status"}
                   for wid, member in self.f.trust.items()}
        first = {"epoch": 1, "previous_sha256": ZERO, "quorum": 2,
                 "members": copy.deepcopy(members), "revoked_keys": []}
        second = {"epoch": 2, "previous_sha256": canonical_hash(first),
                  "quorum": 2, "members": copy.deepcopy(members), "revoked_keys": []}
        self.old_key = self.f.keys["w1"]
        self.old_public = second["members"]["w1"]["public_key_hex"]
        self.f.keys["w1"] = Ed25519PrivateKey.generate()
        new_public = self.f.keys["w1"].public_key().public_bytes_raw().hex()
        second["members"]["w1"]["public_key_hex"] = new_public
        second["revoked_keys"] = [self.old_public]
        self.history = {"schema": SCHEMA, "entries": [
            {"register": first, "signatures": []},
            {"register": second, "signatures": []}]}
        self.history_pin = {"genesis_sha256": canonical_hash(first),
                            "terminal_sha256": canonical_hash(second),
                            "minimum_epoch": 2, "minimum_quorum": 2}
        self.sign_transition()
        self.f.trust["w1"]["public_key_hex"] = new_public
        self.f.repin()

    def sign_transition(self):
        entry = self.history["entries"][1]
        reg = entry["register"]
        self.history_pin["terminal_sha256"] = canonical_hash(reg)
        entry["signatures"] = []
        for wid, key in (("w1", self.old_key), ("w2", self.f.keys["w2"])):
            msg = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                   "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                   "register_sha256": canonical_hash(reg), "witness_id": wid,
                   "decision": "HOLD", "authorization": "DENY"}
            entry["signatures"].append({"witness_id": wid,
                "signature_ed25519_hex": key.sign(bytes.fromhex(digest(msg))).hex()})

    def assess(self):
        f = self.f
        return assess_current(f.fixture.pin, f.fixture.anchor, self.history,
                              self.history_pin, f.external, f.signatures,
                              f.fixture.get_json, f.fixture.get_log)

    def rejected(self):
        r = self.assess()
        self.assertFalse(r["succession_binding_valid"])
        self.assertFalse(r["evidence_consistent"])
        self.assertEqual(r["authorization"], "DENY")
        self.assertFalse(r["merge_authorized"])

    def test_rotated_key_full_chain(self):
        r = self.assess()
        self.assertTrue(r["succession_binding_valid"])
        self.assertEqual(r["sources_verified"], 4)
        self.assertEqual(r["authorization"], "DENY")
        self.assertFalse(r["external_provenance_verified"])

    def test_old_key_signature(self):
        p = self.f.external
        msg = statement(p["anchor_sha256"], p["trust_sha256"], p["quorum"], "w1")
        self.f.signatures[0]["signature_ed25519_hex"] = self.old_key.sign(bytes.fromhex(digest(msg))).hex()
        self.rejected()

    def test_history_rollback(self):
        self.history["entries"].pop()
        self.rejected()

    def test_invalid_transition_signature(self):
        self.history["entries"][1]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.rejected()

    def test_removed_key_not_revoked(self):
        self.history["entries"][1]["register"]["revoked_keys"] = []
        self.sign_transition()
        self.rejected()

    def test_active_revoked_key(self):
        self.history["entries"][1]["register"]["members"]["w1"]["public_key_hex"] = self.old_public
        self.sign_transition()
        self.rejected()

    def test_wrong_terminal_trust(self):
        self.f.external["trust_sha256"] = "a"*64
        self.rejected()

    def test_wrong_quorum(self):
        self.f.external["quorum"] = 3
        self.rejected()

    def test_underlying_log_tampering(self):
        self.f.fixture.logs[self.f.fixture.log] += b"tampered"
        self.rejected()


if __name__ == "__main__":
    unittest.main()
