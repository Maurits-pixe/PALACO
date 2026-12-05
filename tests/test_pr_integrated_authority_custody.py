"""GO-20 v68.1: integrated authority and custody regressions."""
import unittest
import test_pr_independent_anchor_custody as custody
import test_pr_witness_authority_succession as succession
from pr_audit_integrity import canonical_hash
from pr_integrated_authority_custody import assess


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        self.c = custody.FullChainTests("test_valid")
        self.addCleanup(self.c.doCleanups)
        self.c.setUp()
        witnesses = self.c.left["rounds"][0]["evidence"]["witness_trust"]["members"]
        members = {wid: {k: m[k] for k in ("public_key_hex", "organization_id", "domain_id")}
                   for wid, m in witnesses.items()}
        reg = {"epoch": 1, "previous_sha256": succession.ZERO,
               "quorum": 2, "members": members, "revoked_keys": []}
        self.history = {"schema": succession.SCHEMA,
                        "entries": [{"register": reg, "signatures": []}]}
        self.sp = {"genesis_sha256": canonical_hash(reg),
                   "terminal_sha256": canonical_hash(reg),
                   "minimum_epoch": 1, "minimum_quorum": 2}
        self.repin()

    def repin(self):
        self.ip = {"history_sha256": canonical_hash(self.history),
                   "succession_pin_sha256": canonical_hash(self.sp),
                   "custody_pin_sha256": canonical_hash(self.c.pin),
                   "publication_head_sha256": canonical_hash(self.c.head)}

    def repin_register(self):
        digest = canonical_hash(self.history["entries"][0]["register"])
        self.sp["genesis_sha256"] = digest
        self.sp["terminal_sha256"] = digest
        self.repin()

    def check(self):
        c = self.c
        result = assess(c.left, c.lp, c.right, c.rp, c.head, c.receipts,
                        c.trust, c.pin, self.history, self.sp, self.ip)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("physical_custody_verified", "external_authority_verified",
                     "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error):
        result = self.check()
        self.assertFalse(result["integrated_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_full_chain(self):
        result = self.check()
        self.assertTrue(result["integrated_evidence_valid"], result["errors"])

    def test_bad_succession(self):
        self.sp["terminal_sha256"] = "f"*64
        self.repin()
        self.reject("v67_reverification_failed")

    def test_bad_custody_signature(self):
        self.c.receipts["entries"][0]["signature_ed25519_hex"] = "0"*128
        self.reject("v66_reverification_failed")

    def test_integration_anchor(self):
        self.ip["history_sha256"] = "f"*64
        self.reject("integration_anchor_mismatch:history_sha256")

    def test_witness_identity_conflict(self):
        members = self.history["entries"][0]["register"]["members"]
        members[next(iter(members))]["organization_id"] = "different-authority"
        self.repin_register()
        self.reject("publication_witness_not_currently_authorized")

    def test_custody_organization_overlap(self):
        members = self.history["entries"][0]["register"]["members"]
        self.c.trust["a"]["organization_id"] = next(iter(members.values()))["organization_id"]
        self.c.pin["trust_sha256"] = canonical_hash(self.c.trust)
        self.c.sign()
        self.repin()
        self.reject("authority_custody_role_overlap")

    def test_invalid_pin(self):
        self.ip["history_sha256"] = True
        self.reject("invalid_integration_pin")

    def test_broken_publication(self):
        self.c.right["rounds"][1]["previous_sha256"] = "f"*64
        self.reject("v66_reverification_failed")


if __name__ == "__main__":
    unittest.main()
