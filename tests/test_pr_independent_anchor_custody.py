"""GO-20 v66 custody receipt unit regressions; isolate the v65 boundary."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pr_audit_integrity import canonical_hash
from pr_independent_anchor_custody import assess, SCHEMA, STATEMENT
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class CustodyTests(unittest.TestCase):
    def setUp(self):
        self.private = {c: Ed25519PrivateKey.generate() for c in ("a", "b")}
        self.trust = {c: {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-"+c,
            "domain_id": "domain-"+c, "status": "active"}
            for c, key in self.private.items()}
        self.left = {"rounds": [{"evidence": {"witness_trust": {"members": {}}}}]}
        self.right = copy.deepcopy(self.left)
        self.lp = {"last_round": 61}
        self.rp = copy.deepcopy(self.lp)
        self.head = {"fixture": "independent"}
        self.pin = {"trust_sha256": canonical_hash(self.trust),
                    "history_sha256": canonical_hash(self.left),
                    "minimum_round": 61, "quorum": 2}
        self.receipts = {"schema": SCHEMA, "entries": []}
        self.sign()
        mock = patch("pr_independent_anchor_custody.assess_v65", return_value={
            "publication_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"})
        self.prior = mock.start()
        self.addCleanup(mock.stop)

    def sign(self):
        self.receipts["entries"] = []
        for cid, key in self.private.items():
            statement = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                         "custodian_id": cid, "history_sha256": self.pin["history_sha256"],
                         "trust_sha256": self.pin["trust_sha256"],
                         "head_sha256": canonical_hash(self.head),
                         "left_pin_sha256": canonical_hash(self.lp),
                         "right_pin_sha256": canonical_hash(self.rp),
                         "last_round": self.lp["last_round"], "quorum": self.pin["quorum"],
                         "minimum_round": self.pin["minimum_round"],
                         "decision": "HOLD", "authorization": "DENY"}
            self.receipts["entries"].append({"custodian_id": cid,
                "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(statement))).hex()})

    def check(self):
        result = assess(self.left, self.lp, self.right, self.rp, self.head,
                        self.receipts, self.trust, self.pin)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        self.assertFalse(result["physical_custody_verified"])
        return result

    def test_valid(self):
        self.assertTrue(self.check()["custody_evidence_valid"])
        self.prior.assert_called_once()

    def test_invalid_prior(self):
        self.prior.return_value["publication_evidence_valid"] = False
        self.assertIn("v65_reverification_failed", self.check()["errors"])

    def test_forgery(self):
        self.receipts["entries"][0]["signature_ed25519_hex"] = "0"*128
        self.assertIn("invalid_custody_signature", self.check()["errors"])

    def test_head_substitution(self):
        self.head["fixture"] = "changed"
        self.assertFalse(self.check()["custody_evidence_valid"])

    def test_duplicate(self):
        self.receipts["entries"][1] = self.receipts["entries"][0]
        self.assertIn("invalid_or_duplicate_receipt", self.check()["errors"])

    def test_missing_quorum(self):
        self.receipts["entries"].pop()
        self.assertFalse(self.check()["custody_evidence_valid"])

    def test_revoked(self):
        self.trust["a"]["status"] = "revoked"
        self.pin["trust_sha256"] = canonical_hash(self.trust)
        self.sign()
        self.assertIn("revoked_custodian", self.check()["errors"])

    def test_shared_org(self):
        self.trust["b"]["organization_id"] = self.trust["a"]["organization_id"]
        self.pin["trust_sha256"] = canonical_hash(self.trust)
        self.sign()
        self.assertIn("overlapping_custody_roles", self.check()["errors"])

    def test_trust_substitution(self):
        self.trust["a"]["status"] = "revoked"
        self.assertIn("invalid_external_custody_trust", self.check()["errors"])

    def test_boolean_quorum(self):
        self.pin["quorum"] = True
        self.assertIn("invalid_custody_pin", self.check()["errors"])

    def test_history_rollback(self):
        self.pin["minimum_round"] = 62
        self.sign()
        self.assertIn("custody_history_pin_mismatch", self.check()["errors"])

    def test_witness_key_reuse(self):
        self.left["rounds"][0]["evidence"]["witness_trust"]["members"]["w"] = {
            "public_key_hex": self.trust["a"]["public_key_hex"]}
        self.pin["history_sha256"] = canonical_hash(self.left)
        self.sign()
        self.assertIn("overlapping_custody_roles", self.check()["errors"])


class FullChainTests(unittest.TestCase):
    """Use the real v65/v64 chain, not a successful-verdict mock."""
    def setUp(self):
        CustodyTests.setUp(self)
        # Stop only the fixture mock before exercising the real verifier.
        self.doCleanups()
        import test_pr_publication_continuity as fixtures
        base = fixtures.PublicationContinuityTests("test_valid_history_still_hold_deny")
        base.setUp()
        self.addCleanup(base.doCleanups)
        self.publication_fixture = base
        self.left, self.right = base.left, base.right
        self.lp, self.rp, self.head = base.left_pin, base.right_pin, base.head
        self.pin["history_sha256"] = canonical_hash(self.left)
        self.pin["minimum_round"] = self.lp["last_round"]
        self.sign()

    sign = CustodyTests.sign
    check = CustodyTests.check

    def test_valid(self):
        result = self.check()
        self.assertTrue(result["custody_evidence_valid"], result["errors"])
        self.assertEqual(result["receipts_verified"], 2)

    def test_invalid_prior(self):
        self.right["rounds"][1]["previous_sha256"] = "f"*64
        self.assertIn("v65_reverification_failed", self.check()["errors"])


if __name__ == "__main__":
    unittest.main()
