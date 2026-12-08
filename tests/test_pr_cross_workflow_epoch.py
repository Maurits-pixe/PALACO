import copy
import unittest
from scripts.pr_audit_integrity import canonical_hash
from scripts.pr_attestation_chain import digest
from scripts.pr_witness_authority_succession import STATEMENT
from scripts.pr_cross_workflow_epoch import assess_epoch, statement
import test_pr_cross_workflow_succession as fixture


class EpochBindingTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.CurrentWitnessTests()
        self.f.setUp()
        self.repin()
        self.sign()

    def repin(self):
        h = self.f.history
        terminal = h["entries"][-1]["register"]
        self.external = {
            "anchor_sha256": canonical_hash(self.f.f.fixture.anchor),
            "history_sha256": canonical_hash(h),
            "history_pin_sha256": canonical_hash(self.f.history_pin),
            "epoch": terminal["epoch"],
            "terminal_sha256": canonical_hash(terminal),
            "quorum": terminal["quorum"],
        }

    def sign(self):
        self.signatures = [
            {"witness_id": wid, "signature_ed25519_hex":
             self.f.f.keys[wid].sign(bytes.fromhex(digest(statement(self.external, wid)))).hex()}
            for wid in ("w1", "w2")
        ]

    def assess(self):
        f = self.f.f.fixture
        return assess_epoch(f.pin, f.anchor, self.f.history, self.f.history_pin,
                            self.external, self.signatures, f.get_json, f.get_log)

    def rejected(self):
        r = self.assess()
        self.assertFalse(r["epoch_binding_valid"])
        self.assertFalse(r["evidence_consistent"])
        self.assertEqual(r["authorization"], "DENY")
        self.assertFalse(r["merge_authorized"])

    def advance_unchanged(self):
        history = self.f.history
        old = history["entries"][-1]["register"]
        new = copy.deepcopy(old)
        new["epoch"] += 1
        new["previous_sha256"] = canonical_hash(old)
        signatures = []
        for wid in ("w1", "w2"):
            msg = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                   "epoch": new["epoch"], "previous_sha256": new["previous_sha256"],
                   "register_sha256": canonical_hash(new), "witness_id": wid,
                   "decision": "HOLD", "authorization": "DENY"}
            signatures.append({"witness_id": wid, "signature_ed25519_hex":
                self.f.f.keys[wid].sign(bytes.fromhex(digest(msg))).hex()})
        history["entries"].append({"register": new, "signatures": signatures})
        self.f.history_pin["terminal_sha256"] = canonical_hash(new)
        self.f.history_pin["minimum_epoch"] = new["epoch"]
        self.repin()

    def test_exact_epoch(self):
        r = self.assess()
        self.assertTrue(r["epoch_binding_valid"])
        self.assertEqual(r["signatures_verified"], 2)
        self.assertEqual(r["sources_verified"], 4)
        self.assertEqual(r["authorization"], "DENY")

    def test_retained_key_replay(self):
        self.advance_unchanged()
        self.rejected()
        self.assertEqual(self.f.f.fixture.calls, [])

    def test_retained_keys_fresh_signatures(self):
        self.advance_unchanged()
        self.sign()
        self.assertTrue(self.assess()["epoch_binding_valid"])

    def test_legacy_signature_replay(self):
        self.signatures = self.f.f.signatures
        self.rejected()

    def test_modified_epoch(self):
        self.external["epoch"] += 1
        self.rejected()

    def test_wrong_terminal(self):
        self.external["terminal_sha256"] = "c"*64
        self.rejected()

    def test_wrong_history_digest(self):
        self.external["history_sha256"] = "c"*64
        self.rejected()

    def test_wrong_history_pin_digest(self):
        self.external["history_pin_sha256"] = "c"*64
        self.rejected()

    def test_duplicate_witness(self):
        self.signatures[1] = self.signatures[0].copy()
        self.rejected()

    def test_log_tampering(self):
        self.f.f.fixture.logs[self.f.f.fixture.log] += b"tampered"
        self.rejected()


if __name__ == "__main__":
    unittest.main()
