"""GO-20 v70.1: temporal signatures and full offline chain regressions."""
import unittest
from unittest.mock import patch
import test_pr_epoch_bound_witness_authority as epoch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pr_audit_integrity import canonical_hash
from pr_independent_temporal_authority import assess, SCHEMA, STATEMENT


class TemporalTests(unittest.TestCase):
    def setUp(self):
        self.base = epoch.FullEpochChainTests("test_real_chain")
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.keys = {aid: Ed25519PrivateKey.generate() for aid in ("time-a", "time-b")}
        self.trust = {aid: {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-"+aid,
            "domain_id": "domain-"+aid, "status": "active"}
            for aid, key in self.keys.items()}
        self.claims = {"schema": SCHEMA, "entries": [
            {"round": b["round"], "binding_sha256": canonical_hash(b),
             "observed_unix": 1000+i, "signatures": []}
            for i, b in enumerate(self.base.bindings["entries"])]}
        self.pin = {"trust_sha256": canonical_hash(self.trust),
                    "epoch_pin_sha256": canonical_hash(self.base.pin),
                    "minimum_unix": 900, "maximum_unix": 1100, "quorum": 2,
                    "claims_sha256": ""}
        self.sign()

    def sign(self):
        self.pin["trust_sha256"] = canonical_hash(self.trust)
        for claim in self.claims["entries"]:
            claim["signatures"] = []
            for aid, key in self.keys.items():
                stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                        "round": claim["round"], "binding_sha256": claim["binding_sha256"],
                        "observed_unix": claim["observed_unix"],
                        "epoch_pin_sha256": self.pin["epoch_pin_sha256"],
                        "trust_sha256": self.pin["trust_sha256"],
                        "minimum_unix": self.pin["minimum_unix"],
                        "maximum_unix": self.pin["maximum_unix"],
                        "quorum": self.pin["quorum"], "authority_id": aid,
                        "decision": "HOLD", "authorization": "DENY"}
                claim["signatures"].append({"authority_id": aid,
                    "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["claims_sha256"] = canonical_hash(self.claims)

    def check(self, real=False):
        e, b = self.base, self.base.base
        c = b.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, b.history, b.sp, b.ip, e.bindings, e.pin,
                self.claims, self.trust, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_independent_temporal_authority.assess_v69", return_value={
                    "epoch_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "external_authority_verified",
                     "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["temporal_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["temporal_evidence_valid"], result["errors"])
        self.assertEqual(result["rounds_verified"], 2)

    def test_real_prior_failure(self):
        self.base.bindings["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.reject("v69_reverification_failed", True)

    def test_rollback(self):
        self.claims["entries"][1]["observed_unix"] = 999
        self.sign()
        self.reject("invalid_temporal_claim")

    def test_upper_bound(self):
        self.claims["entries"][1]["observed_unix"] = 1101
        self.sign()
        self.reject("invalid_temporal_claim")

    def test_lower_bound(self):
        self.claims["entries"][0]["observed_unix"] = 899
        self.sign()
        self.reject("invalid_temporal_claim")

    def test_forgery(self):
        self.claims["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("invalid_temporal_signature")

    def test_replay(self):
        self.claims["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.claims["entries"][0]["signatures"][0]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_temporal_signature")

    def test_duplicate_signer(self):
        sigs = self.claims["entries"][0]["signatures"]
        sigs[1] = dict(sigs[0])
        self.repin()
        self.reject("invalid_temporal_signer")

    def test_missing_quorum(self):
        self.claims["entries"][0]["signatures"].pop()
        self.repin()
        self.reject("invalid_temporal_claim")

    def test_revoked_authority(self):
        self.trust["time-a"]["status"] = "revoked"
        self.sign()
        self.reject("invalid_temporal_authority")

    def test_shared_custody_org(self):
        self.trust["time-a"]["organization_id"] = self.base.base.c.trust["a"]["organization_id"]
        self.sign()
        self.reject("temporal_role_overlap")

    def test_shared_witness_key(self):
        members = self.base.base.history["entries"][0]["register"]["members"]
        self.trust["time-a"]["public_key_hex"] = next(iter(members.values()))["public_key_hex"]
        self.sign()
        self.reject("temporal_role_overlap")

    def test_anchor_mismatch(self):
        self.pin["claims_sha256"] = "f"*64
        self.reject("temporal_anchor_mismatch:claims_sha256")

    def test_wrong_binding(self):
        self.claims["entries"][0]["binding_sha256"] = "f"*64
        self.sign()
        self.reject("invalid_temporal_claim")

    def test_boolean_time(self):
        self.claims["entries"][0]["observed_unix"] = True
        self.sign()
        self.reject("invalid_temporal_claim")

    def test_equal_time_allowed(self):
        self.claims["entries"][1]["observed_unix"] = 1000
        self.sign()
        self.assertTrue(self.check()["temporal_evidence_valid"])


if __name__ == "__main__":
    unittest.main()
