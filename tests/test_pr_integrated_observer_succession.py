"""GO-20 v76.1: integrated observer succession regressions."""
import copy
import unittest
from unittest.mock import patch
import test_pr_temporal_window_checkpoints as checkpoints
from pr_audit_integrity import canonical_hash
from pr_checkpoint_observer_succession import SCHEMA, STATEMENT, ZERO
from pr_integrated_observer_succession import assess
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class IntegratedObserverTests(unittest.TestCase):
    def setUp(self):
        self.c = checkpoints.CheckpointTests("test_real_chain")
        self.addCleanup(self.c.doCleanups)
        self.c.setUp()
        members = {oid: {k: v[k] for k in ("public_key_hex", "organization_id", "domain_id")}
                   for oid, v in self.c.observers.items()}
        reg = {"epoch": 1, "previous_sha256": ZERO, "quorum": 2,
               "members": members, "revoked_keys": []}
        self.history = {"schema": SCHEMA, "entries": [{"register": reg, "signatures": []}]}
        self.repin()

    def repin(self):
        entries = self.history["entries"]
        self.sp = {"genesis_sha256": canonical_hash(entries[0]["register"]),
                   "terminal_sha256": canonical_hash(entries[-1]["register"]),
                   "minimum_epoch": len(entries), "minimum_quorum": 2}
        self.pin = {"observer_history_sha256": canonical_hash(self.history),
                    "observer_succession_pin_sha256": canonical_hash(self.sp),
                    "checkpoint_pin_sha256": canonical_hash(self.c.pin),
                    "window_pin_sha256": canonical_hash(self.c.w.pin)}

    def rotate(self, reg):
        previous = self.history["entries"][-1]["register"]
        reg = copy.deepcopy(reg)
        reg["epoch"] = previous["epoch"] + 1
        reg["previous_sha256"] = canonical_hash(previous)
        sigs = []
        for oid, key in self.c.keys.items():
            stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "observer_id": oid,
                    "decision": "HOLD", "authorization": "DENY"}
            sigs.append({"observer_id": oid, "signature_ed25519_hex":
                         key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.history["entries"].append({"register": reg, "signatures": sigs})
        self.repin()

    def check(self, real=False):
        q = self.c
        w, b = q.w, q.w.b
        t = b.t
        e, p = t.base, t.base.base
        c = p.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, p.history, p.sp, p.ip, e.bindings, e.pin,
                t.claims, t.trust, t.pin, b.history, b.sp, b.cp,
                w.windows, w.pin, q.left, q.right, q.observers, q.pin,
                self.history, self.sp, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_integrated_observer_succession.assess_v74", return_value={
                    "checkpoint_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "global_non_equivocation_verified",
                     "external_authority_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["integrated_observer_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["integrated_observer_evidence_valid"], result["errors"])

    def test_real_signed_equivocation(self):
        self.c.right["entries"][0]["checkpoint"]["window_sha256"] = "f"*64
        self.c.sign()
        self.repin()
        self.reject("v74_reverification_failed", True)

    def test_real_signed_successor(self):
        self.rotate(self.history["entries"][0]["register"])
        result = self.check(True)
        self.assertTrue(result["integrated_observer_evidence_valid"], result["errors"])

    def test_successor_forgery(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"][-1]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("v75_reverification_failed")

    def test_terminal_rollback(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"].pop()
        self.reject("v75_reverification_failed")

    def test_combined_anchor(self):
        self.pin["observer_history_sha256"] = "f"*64
        self.reject("integrated_observer_anchor_mismatch:observer_history_sha256")

    def test_boolean_pin(self):
        self.pin["checkpoint_pin_sha256"] = True
        self.reject("invalid_integrated_observer_pin")

    def test_identity_conflict(self):
        self.history["entries"][0]["register"]["members"]["observer-a"]["domain_id"] = "changed"
        self.repin()
        self.reject("checkpoint_observer_not_currently_authorized")

    def new_member(self):
        key = Ed25519PrivateKey.generate()
        return {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-extra-observer",
            "domain_id": "domain-extra-observer"}

    def test_quorum_floor(self):
        reg = self.history["entries"][0]["register"]
        reg["members"]["extra"] = self.new_member()
        reg["quorum"] = 3
        self.repin()
        self.reject("checkpoint_quorum_below_observer_floor")

    def test_retired_observer(self):
        reg = copy.deepcopy(self.history["entries"][0]["register"])
        removed = reg["members"].pop("observer-a")
        reg["members"]["extra"] = self.new_member()
        reg["revoked_keys"] = [removed["public_key_hex"]]
        self.rotate(reg)
        self.reject("checkpoint_observer_not_currently_authorized")

    def test_historical_revoked_key_overlap(self):
        reg = self.history["entries"][0]["register"]
        reg["revoked_keys"] = [self.c.w.b.t.trust["time-a"]["public_key_hex"]]
        self.repin()
        self.reject("historical_observer_key_overlap")

    def test_extra_observer_org_overlap(self):
        reg = self.history["entries"][0]["register"]
        extra = self.new_member()
        extra["organization_id"] = self.c.w.b.t.trust["time-a"]["organization_id"]
        reg["members"]["extra"] = extra
        self.repin()
        self.reject("historical_observer_role_overlap")

    def test_retired_observer_org_overlap(self):
        reg = self.history["entries"][0]["register"]
        extra = self.new_member()
        extra["organization_id"] = self.c.w.b.t.trust["time-a"]["organization_id"]
        reg["members"]["extra"] = extra
        terminal = copy.deepcopy(reg)
        del terminal["members"]["extra"]
        terminal["revoked_keys"] = [extra["public_key_hex"]]
        self.rotate(terminal)
        self.reject("historical_observer_role_overlap")


if __name__ == "__main__":
    unittest.main()
