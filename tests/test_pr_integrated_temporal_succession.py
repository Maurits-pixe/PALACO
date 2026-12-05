"""GO-20 v72.1: integrated temporal succession regressions."""
import unittest
import copy
from unittest.mock import patch
import test_pr_independent_temporal_authority as temporal
from pr_audit_integrity import canonical_hash
from pr_temporal_authority_succession import SCHEMA, STATEMENT, ZERO
from pr_integrated_temporal_succession import assess
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class IntegratedTemporalTests(unittest.TestCase):
    def setUp(self):
        self.t = temporal.TemporalTests("test_real_chain")
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        members = {aid: {k: v[k] for k in ("public_key_hex", "organization_id", "domain_id")}
                   for aid, v in self.t.trust.items()}
        reg = {"epoch": 1, "previous_sha256": ZERO, "quorum": 2,
               "members": members, "revoked_keys": []}
        self.history = {"schema": SCHEMA, "entries": [{"register": reg, "signatures": []}]}
        self.repin()

    def repin(self):
        entries = self.history["entries"]
        self.sp = {"genesis_sha256": canonical_hash(entries[0]["register"]),
                   "terminal_sha256": canonical_hash(entries[-1]["register"]),
                   "minimum_epoch": len(entries), "minimum_quorum": 2}
        self.cp = {"temporal_history_sha256": canonical_hash(self.history),
                   "temporal_succession_pin_sha256": canonical_hash(self.sp),
                   "temporal_pin_sha256": canonical_hash(self.t.pin),
                   "epoch_pin_sha256": canonical_hash(self.t.base.pin)}

    def rotate(self, reg):
        previous = self.history["entries"][-1]["register"]
        reg = copy.deepcopy(reg)
        reg["epoch"] = previous["epoch"] + 1
        reg["previous_sha256"] = canonical_hash(previous)
        sigs = []
        for aid, key in self.t.keys.items():
            stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "authority_id": aid,
                    "decision": "HOLD", "authorization": "DENY"}
            sigs.append({"authority_id": aid, "signature_ed25519_hex":
                         key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.history["entries"].append({"register": reg, "signatures": sigs})
        self.repin()

    def check(self, real=False):
        t = self.t
        e, b = t.base, t.base.base
        c = b.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, b.history, b.sp, b.ip, e.bindings, e.pin,
                t.claims, t.trust, t.pin, self.history, self.sp, self.cp)
        if real:
            result = assess(*args)
        else:
            with patch("pr_integrated_temporal_succession.assess_v70", return_value={
                    "temporal_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "external_authority_verified",
                     "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["integrated_temporal_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["integrated_temporal_evidence_valid"], result["errors"])

    def test_real_temporal_forgery(self):
        self.t.claims["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.t.repin()
        self.repin()
        self.reject("v70_reverification_failed", True)

    def test_signed_successor(self):
        self.rotate(self.history["entries"][0]["register"])
        result = self.check(True)
        self.assertTrue(result["integrated_temporal_evidence_valid"], result["errors"])

    def test_successor_forgery(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"][-1]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("v71_reverification_failed")

    def test_terminal_rollback(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"].pop()
        self.reject("v71_reverification_failed")

    def test_combined_anchor(self):
        self.cp["temporal_history_sha256"] = "f"*64
        self.reject("combined_temporal_anchor_mismatch:temporal_history_sha256")

    def test_boolean_pin(self):
        self.cp["epoch_pin_sha256"] = True
        self.reject("invalid_combined_temporal_pin")

    def test_identity_conflict(self):
        self.history["entries"][0]["register"]["members"]["time-a"]["domain_id"] = "changed"
        self.repin()
        self.reject("temporal_authority_not_currently_authorized")

    def new_member(self):
        key = Ed25519PrivateKey.generate()
        return {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-extra",
            "domain_id": "domain-extra"}

    def test_quorum_floor(self):
        reg = self.history["entries"][0]["register"]
        reg["members"]["extra"] = self.new_member()
        reg["quorum"] = 3
        self.repin()
        self.reject("temporal_quorum_below_authority_floor")

    def test_retired_temporal_signer(self):
        reg = copy.deepcopy(self.history["entries"][0]["register"])
        removed = reg["members"].pop("time-a")
        reg["members"]["extra"] = self.new_member()
        reg["revoked_keys"] = [removed["public_key_hex"]]
        self.rotate(reg)
        self.reject("temporal_authority_not_currently_authorized")

    def test_historical_revoked_key_overlap(self):
        reg = self.history["entries"][0]["register"]
        reg["revoked_keys"] = [self.t.base.base.c.trust["a"]["public_key_hex"]]
        self.repin()
        self.reject("historical_temporal_key_overlap")

    def test_extra_authority_org_overlap(self):
        reg = self.history["entries"][0]["register"]
        extra = self.new_member()
        extra["organization_id"] = self.t.base.base.c.trust["a"]["organization_id"]
        reg["members"]["extra"] = extra
        self.repin()
        self.reject("historical_temporal_role_overlap")


if __name__ == "__main__":
    unittest.main()
