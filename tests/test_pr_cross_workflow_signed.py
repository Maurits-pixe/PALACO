import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.pr_audit_integrity import canonical_hash
from scripts.pr_attestation_chain import digest
from scripts.pr_cross_workflow_signed import assess_signed, statement
import test_pr_cross_workflow_anchored as anchored_fixture


class SignedAnchorTests(unittest.TestCase):
    def setUp(self):
        self.fixture = anchored_fixture.AnchoredTests()
        self.fixture.setUp()
        self.keys = {wid: Ed25519PrivateKey.generate() for wid in ("w1", "w2", "w3")}
        self.trust = {
            wid: {"public_key_hex": key.public_key().public_bytes_raw().hex(),
                  "organization_id": "org-" + wid, "domain_id": "domain-" + wid,
                  "status": "active"}
            for wid, key in self.keys.items()
        }
        self.repin()

    def repin(self):
        self.external = {"anchor_sha256": canonical_hash(self.fixture.anchor),
                         "trust_sha256": canonical_hash(self.trust), "quorum": 2}
        self.signatures = []
        for wid in ("w1", "w2"):
            msg = statement(self.external["anchor_sha256"], self.external["trust_sha256"],
                            self.external["quorum"], wid)
            self.signatures.append({"witness_id": wid, "signature_ed25519_hex":
                                    self.keys[wid].sign(bytes.fromhex(digest(msg))).hex()})

    def assess(self):
        f = self.fixture
        return assess_signed(f.pin, f.anchor, self.trust, self.external,
                             self.signatures, f.get_json, f.get_log)

    def rejected(self):
        r = self.assess()
        self.assertFalse(r["signed_anchor_valid"])
        self.assertFalse(r["evidence_consistent"])
        self.assertEqual(r["decision"], "HOLD")
        self.assertEqual(r["authorization"], "DENY")
        for field in ("external_provenance_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(r[field], False)

    def test_real_ed25519_full_chain(self):
        r = self.assess()
        self.assertTrue(r["signed_anchor_valid"])
        self.assertTrue(r["digest_binding_verified"])
        self.assertEqual(r["signatures_verified"], 2)
        self.assertEqual(r["sources_verified"], 4)
        self.assertEqual(r["authorization"], "DENY")
        self.assertFalse(r["external_provenance_verified"])

    def test_signature_tampering(self):
        self.signatures[0]["signature_ed25519_hex"] = "0"*128
        self.rejected()
        self.assertEqual(self.fixture.calls, [])

    def test_duplicate_witness(self):
        self.signatures[1] = self.signatures[0].copy()
        self.rejected()

    def test_insufficient_quorum(self):
        self.signatures.pop()
        self.rejected()

    def test_revoked_witness(self):
        self.trust["w1"]["status"] = "revoked"
        self.repin()
        self.rejected()

    def test_shared_public_key(self):
        self.trust["w2"]["public_key_hex"] = self.trust["w1"]["public_key_hex"]
        self.repin()
        self.rejected()

    def test_shared_organization(self):
        self.trust["w2"]["organization_id"] = self.trust["w1"]["organization_id"]
        self.repin()
        self.rejected()

    def test_shared_domain(self):
        self.trust["w2"]["domain_id"] = self.trust["w1"]["domain_id"]
        self.repin()
        self.rejected()

    def test_unpinned_trust_change(self):
        self.trust["w3"]["status"] = "revoked"
        self.rejected()

    def test_unpinned_anchor_change(self):
        self.fixture.anchor["sources"][self.fixture.role]["log_sha256"] = "c"*64
        self.rejected()

    def test_repin_without_resigning(self):
        self.fixture.anchor["sources"][self.fixture.role]["log_sha256"] = "c"*64
        self.external["anchor_sha256"] = canonical_hash(self.fixture.anchor)
        self.rejected()

    def test_wrong_signer_identity(self):
        self.signatures[0]["witness_id"] = "w3"
        self.rejected()

    def test_valid_signatures_cannot_bypass_log_integrity(self):
        self.fixture.logs[self.fixture.log] += b"tampered"
        self.rejected()

    def test_valid_signatures_cannot_bypass_attempt_check(self):
        self.fixture.data[self.fixture.run]["run_attempt"] = 1
        self.rejected()


if __name__ == "__main__":
    unittest.main()
