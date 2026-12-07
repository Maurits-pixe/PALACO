"""GO-20 v74.1: independent checkpoint signatures and equivocation regressions."""
import copy
import unittest
from unittest.mock import patch
import test_pr_temporal_authority_windows as windows
from pr_audit_integrity import canonical_hash
from pr_temporal_window_checkpoints import assess, SCHEMA, STATEMENT, ZERO
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.w = windows.WindowTests("test_real_chain_two_epochs")
        self.addCleanup(self.w.doCleanups)
        self.w.setUp()
        self.keys = {oid: Ed25519PrivateKey.generate() for oid in ("observer-a", "observer-b")}
        self.observers = {oid: {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-"+oid,
            "domain_id": "domain-"+oid, "status": "active"}
            for oid, key in self.keys.items()}
        self.left = {"schema": SCHEMA, "entries": []}
        previous = ZERO
        for window in self.w.windows["entries"]:
            cp = {"epoch": window["epoch"], "previous_sha256": previous,
                  "window_sha256": canonical_hash(window),
                  "register_sha256": window["register_sha256"]}
            self.left["entries"].append({"checkpoint": cp, "signatures": []})
            previous = canonical_hash(cp)
        self.right = copy.deepcopy(self.left)
        self.pin = {"window_pin_sha256": canonical_hash(self.w.pin),
                    "observers_sha256": canonical_hash(self.observers),
                    "terminal_sha256": previous, "minimum_epoch": 2, "quorum": 2}
        self.sign()

    def sign(self):
        self.pin["observers_sha256"] = canonical_hash(self.observers)
        for view in (self.left, self.right):
            previous = ZERO
            for record in view["entries"]:
                cp = record["checkpoint"]
                cp["previous_sha256"] = previous
                previous = canonical_hash(cp)
                record["signatures"] = []
                for oid, key in self.keys.items():
                    stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                            "epoch": cp["epoch"], "checkpoint_sha256": previous,
                            "window_pin_sha256": self.pin["window_pin_sha256"],
                            "observers_sha256": self.pin["observers_sha256"],
                            "quorum": self.pin["quorum"], "observer_id": oid,
                            "decision": "HOLD", "authorization": "DENY"}
                    record["signatures"].append({"observer_id": oid,
                        "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["left_sha256"] = canonical_hash(self.left)
        self.pin["right_sha256"] = canonical_hash(self.right)

    def check(self, real=False):
        w, b = self.w, self.w.b
        t = b.t
        e, p = t.base, t.base.base
        c = p.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, p.history, p.sp, p.ip, e.bindings, e.pin,
                t.claims, t.trust, t.pin, b.history, b.sp, b.cp,
                w.windows, w.pin, self.left, self.right, self.observers, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_temporal_window_checkpoints.assess_v73", return_value={
                    "window_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "global_non_equivocation_verified",
                     "external_authority_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["checkpoint_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["checkpoint_evidence_valid"], result["errors"])
        self.assertEqual(result["epochs_verified"], 2)

    def test_real_signed_equivocation(self):
        self.right["entries"][0]["checkpoint"]["window_sha256"] = "f"*64
        self.sign()
        self.reject("conflicting_signed_checkpoint_views", True)

    def test_real_prior_failure(self):
        self.w.windows["entries"][0]["start_unix"] = 901
        self.reject("v73_reverification_failed", True)

    def test_invalid_signature(self):
        self.left["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("invalid_checkpoint_signature")

    def test_signature_replay(self):
        self.left["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.left["entries"][0]["signatures"][0]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_checkpoint_signature")

    def test_duplicate_signer(self):
        sigs = self.left["entries"][0]["signatures"]
        sigs[1] = dict(sigs[0])
        self.repin()
        self.reject("invalid_checkpoint_signer")

    def test_missing_quorum(self):
        self.left["entries"][0]["signatures"].pop()
        self.repin()
        self.reject("invalid_checkpoint_record")

    def test_missing_epoch(self):
        self.right["entries"].pop()
        self.repin()
        self.reject("incomplete_checkpoint_view")

    def test_broken_link(self):
        self.right["entries"][1]["checkpoint"]["previous_sha256"] = ZERO
        self.repin()
        self.reject("invalid_checkpoint_chain")

    def test_terminal_substitution(self):
        self.pin["terminal_sha256"] = "f"*64
        self.reject("checkpoint_terminal_mismatch")

    def test_epoch_rollback(self):
        self.pin["minimum_epoch"] = 3
        self.reject("checkpoint_epoch_rollback")

    def test_both_views_wrong_window(self):
        for view in (self.left, self.right):
            view["entries"][-1]["checkpoint"]["window_sha256"] = "f"*64
        self.sign()
        self.pin["terminal_sha256"] = canonical_hash(self.left["entries"][-1]["checkpoint"])
        self.reject("checkpoint_window_binding_mismatch")

    def test_anchor_mismatch(self):
        self.pin["left_sha256"] = "f"*64
        self.reject("checkpoint_anchor_mismatch:left_sha256")

    def test_revoked_observer(self):
        self.observers["observer-a"]["status"] = "revoked"
        self.sign()
        self.reject("invalid_checkpoint_observer")

    def test_temporal_role_overlap(self):
        self.observers["observer-a"]["organization_id"] = self.w.b.t.trust["time-a"]["organization_id"]
        self.sign()
        self.reject("checkpoint_observer_role_overlap")

    def test_observer_key_overlap(self):
        self.observers["observer-a"]["public_key_hex"] = self.observers["observer-b"]["public_key_hex"]
        self.sign()
        self.reject("checkpoint_observer_role_overlap")

    def test_boolean_quorum(self):
        self.pin["quorum"] = True
        self.reject("invalid_checkpoint_pin")

    def test_register_binding_mismatch(self):
        for view in (self.left, self.right):
            view["entries"][-1]["checkpoint"]["register_sha256"] = "f"*64
        self.sign()
        self.pin["terminal_sha256"] = canonical_hash(self.left["entries"][-1]["checkpoint"])
        self.reject("checkpoint_window_binding_mismatch")


if __name__ == "__main__":
    unittest.main()
