"""GO-20 v77.1: observer epoch binding regressions."""
import unittest
from unittest.mock import patch
import test_pr_integrated_observer_succession as integrated
from pr_audit_integrity import canonical_hash
from pr_epoch_bound_observer_authority import assess, SCHEMA, STATEMENT


class ObserverEpochTests(unittest.TestCase):
    def setUp(self):
        self.b = integrated.IntegratedObserverTests("test_real_chain")
        self.addCleanup(self.b.doCleanups)
        self.b.setUp()
        self.b.rotate(self.b.history["entries"][0]["register"])
        self.bindings = {"schema": SCHEMA, "entries": [
            {"checkpoint_epoch": i+1, "observer_epoch": i+1,
             "register_sha256": canonical_hash(self.b.history["entries"][i]["register"]),
             "left_record_sha256": canonical_hash(lrec),
             "right_record_sha256": canonical_hash(rrec), "signatures": []}
            for i, (lrec, rrec) in enumerate(zip(self.b.c.left["entries"], self.b.c.right["entries"]))]}
        self.pin = {"observer_pin_sha256": canonical_hash(self.b.pin),
                    "minimum_epoch": 1, "bindings_sha256": ""}
        self.sign()

    def sign(self):
        for binding in self.bindings["entries"]:
            binding["signatures"] = []
            for oid, key in self.b.c.keys.items():
                stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                        **{k: binding[k] for k in ("checkpoint_epoch", "observer_epoch",
                            "register_sha256", "left_record_sha256", "right_record_sha256")},
                        "observer_pin_sha256": self.pin["observer_pin_sha256"],
                        "minimum_epoch": self.pin["minimum_epoch"],
                        "observer_id": oid, "decision": "HOLD", "authorization": "DENY"}
                binding["signatures"].append({"observer_id": oid,
                    "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["bindings_sha256"] = canonical_hash(self.bindings)

    def check(self, real=False):
        b, q = self.b, self.b.c
        w, tb = q.w, q.w.b
        t = tb.t
        e, p = t.base, t.base.base
        c = p.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, p.history, p.sp, p.ip, e.bindings, e.pin,
                t.claims, t.trust, t.pin, tb.history, tb.sp, tb.cp,
                w.windows, w.pin, q.left, q.right, q.observers, q.pin,
                b.history, b.sp, b.pin, self.bindings, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_epoch_bound_observer_authority.assess_v76", return_value={
                    "integrated_observer_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "global_non_equivocation_verified",
                     "external_authority_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["observer_epoch_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["observer_epoch_evidence_valid"], result["errors"])
        self.assertEqual(result["checkpoints_verified"], 2)

    def test_real_forgery(self):
        self.bindings["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("invalid_observer_epoch_signature", True)

    def test_real_prior_failure(self):
        self.b.sp["terminal_sha256"] = "f"*64
        self.reject("v76_reverification_failed", True)

    def test_epoch_rollback(self):
        self.bindings["entries"][0]["observer_epoch"] = 2
        self.bindings["entries"][0]["register_sha256"] = canonical_hash(self.b.history["entries"][1]["register"])
        self.bindings["entries"][1]["observer_epoch"] = 1
        self.sign()
        self.reject("invalid_observer_epoch_binding")

    def test_equal_epoch(self):
        self.bindings["entries"][1]["observer_epoch"] = 1
        self.bindings["entries"][1]["register_sha256"] = canonical_hash(self.b.history["entries"][0]["register"])
        self.sign()
        self.assertTrue(self.check(True)["observer_epoch_evidence_valid"])

    def test_epoch_floor(self):
        self.pin["minimum_epoch"] = 2
        self.sign()
        self.reject("invalid_observer_epoch_binding")

    def test_wrong_register(self):
        self.bindings["entries"][0]["register_sha256"] = "f"*64
        self.sign()
        self.reject("observer_epoch_register_mismatch")

    def test_left_binding(self):
        self.bindings["entries"][0]["left_record_sha256"] = "f"*64
        self.sign()
        self.reject("invalid_observer_epoch_binding")

    def test_right_binding(self):
        self.bindings["entries"][0]["right_record_sha256"] = "f"*64
        self.sign()
        self.reject("invalid_observer_epoch_binding")

    def test_missing_coverage(self):
        self.bindings["entries"].pop()
        self.repin()
        self.reject("incomplete_observer_epoch_coverage")

    def test_duplicate_signer(self):
        sigs = self.bindings["entries"][0]["signatures"]
        sigs[1] = dict(sigs[0])
        self.repin()
        self.reject("invalid_observer_epoch_signer")

    def test_missing_quorum(self):
        self.bindings["entries"][0]["signatures"].pop()
        self.repin()
        self.reject("invalid_observer_epoch_quorum")

    def test_signature_replay(self):
        self.bindings["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.bindings["entries"][0]["signatures"][0]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_observer_epoch_signature")

    def test_anchor_mismatch(self):
        self.pin["bindings_sha256"] = "f"*64
        self.reject("observer_epoch_anchor_mismatch")

    def test_boolean_epoch(self):
        self.bindings["entries"][0]["observer_epoch"] = True
        self.sign()
        self.reject("invalid_observer_epoch_binding")

    def test_historical_identity_mismatch(self):
        self.b.c.observers["observer-a"]["domain_id"] = "different"
        self.reject("checkpoint_signer_not_authorized_in_epoch")

    def test_historical_quorum_floor(self):
        self.b.c.pin["quorum"] = 1
        self.reject("observer_epoch_quorum_below_floor")


if __name__ == "__main__":
    unittest.main()
