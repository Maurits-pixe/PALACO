"""GO-20 v73.1: temporal window signatures and integrated regressions."""
import unittest
from unittest.mock import patch
import test_pr_integrated_temporal_succession as integrated
from pr_audit_integrity import canonical_hash
from pr_temporal_authority_windows import assess, SCHEMA, STATEMENT


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.b = integrated.IntegratedTemporalTests("test_real_chain")
        self.addCleanup(self.b.doCleanups)
        self.b.setUp()
        self.b.rotate(self.b.history["entries"][0]["register"])
        self.windows = {"schema": SCHEMA, "entries": [
            {"epoch": i+1, "register_sha256": canonical_hash(entry["register"]),
             "start_unix": start, "end_unix": end, "signatures": []}
            for i, (entry, (start, end)) in enumerate(zip(
                self.b.history["entries"], [(900, 1000), (1001, 1100)]))]}
        self.pin = {"combined_pin_sha256": canonical_hash(self.b.cp),
                    "minimum_epoch": 1, "windows_sha256": ""}
        self.sign()

    def sign(self):
        for window in self.windows["entries"]:
            window["signatures"] = []
            for aid, key in self.b.t.keys.items():
                stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                        "epoch": window["epoch"], "register_sha256": window["register_sha256"],
                        "start_unix": window["start_unix"], "end_unix": window["end_unix"],
                        "combined_pin_sha256": self.pin["combined_pin_sha256"],
                        "authority_id": aid, "decision": "HOLD", "authorization": "DENY"}
                window["signatures"].append({"authority_id": aid,
                    "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["windows_sha256"] = canonical_hash(self.windows)

    def check(self, real=False):
        b, t = self.b, self.b.t
        e, p = t.base, t.base.base
        c = p.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, p.history, p.sp, p.ip, e.bindings, e.pin,
                t.claims, t.trust, t.pin, b.history, b.sp, b.cp,
                self.windows, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_temporal_authority_windows.assess_v72", return_value={
                    "integrated_temporal_evidence_valid": True,
                    "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "external_authority_verified",
                     "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["window_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain_two_epochs(self):
        result = self.check(True)
        self.assertTrue(result["window_evidence_valid"], result["errors"])
        self.assertEqual(result["rounds_verified"], 2)

    def test_real_chain_forgery(self):
        self.windows["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("invalid_window_signature", True)

    def test_real_prior_failure(self):
        self.b.sp["terminal_sha256"] = "f"*64
        self.reject("v72_reverification_failed", True)

    def test_overlap(self):
        self.windows["entries"][1]["start_unix"] = 1000
        self.sign()
        self.reject("invalid_or_overlapping_window")

    def test_reversed_window(self):
        self.windows["entries"][0]["end_unix"] = 899
        self.sign()
        self.reject("invalid_or_overlapping_window")

    def test_gap(self):
        self.windows["entries"][1]["start_unix"] = 1002
        self.sign()
        self.reject("claim_outside_authorized_window")

    def test_epoch_floor(self):
        self.pin["minimum_epoch"] = 2
        self.reject("claim_outside_authorized_window")

    def test_missing_window(self):
        self.windows["entries"].pop()
        self.repin()
        self.reject("incomplete_window_coverage")

    def test_wrong_register(self):
        self.windows["entries"][0]["register_sha256"] = "f"*64
        self.sign()
        self.reject("invalid_or_overlapping_window")

    def test_duplicate_signer(self):
        sigs = self.windows["entries"][0]["signatures"]
        sigs[1] = dict(sigs[0])
        self.repin()
        self.reject("invalid_window_signer")

    def test_missing_quorum(self):
        self.windows["entries"][0]["signatures"].pop()
        self.repin()
        self.reject("invalid_or_overlapping_window")

    def test_signature_replay(self):
        self.windows["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.windows["entries"][0]["signatures"][0]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_window_signature")

    def test_unpinned_window(self):
        self.windows["entries"][0]["start_unix"] = 901
        self.reject("window_anchor_mismatch")

    def test_boolean_bound(self):
        self.windows["entries"][0]["start_unix"] = True
        self.sign()
        self.reject("invalid_or_overlapping_window")

    def test_claim_authority_mismatch(self):
        self.b.t.trust["time-a"]["organization_id"] = "different"
        self.reject("authority_not_valid_in_window")

    def test_historical_quorum_floor(self):
        self.b.t.pin["quorum"] = 1
        self.reject("window_quorum_below_floor")


if __name__ == "__main__":
    unittest.main()
