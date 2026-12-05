"""GO-20 v78.1: independent observer epoch attestation regressions."""
import copy
import unittest
from unittest.mock import patch
import test_pr_epoch_bound_observer_authority as epoch
from pr_audit_integrity import canonical_hash
from pr_independent_observer_epoch_attestation import assess, SCHEMA, STATEMENT, ZERO
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class EpochAttestationTests(unittest.TestCase):
    def setUp(self):
        self.e = epoch.ObserverEpochTests("test_real_chain")
        self.addCleanup(self.e.doCleanups)
        self.e.setUp()
        self.keys = {aid: Ed25519PrivateKey.generate() for aid in ("attestor-a", "attestor-b")}
        self.attestors = {aid: {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-"+aid,
            "domain_id": "domain-"+aid, "status": "active"}
            for aid, key in self.keys.items()}
        self.a = {"schema": SCHEMA, "entries": []}
        previous = ZERO
        for binding in self.e.bindings["entries"]:
            record = {"checkpoint_epoch": binding["checkpoint_epoch"],
                      "observer_epoch": binding["observer_epoch"],
                      "register_sha256": binding["register_sha256"],
                      "binding_sha256": canonical_hash(binding), "previous_sha256": previous}
            self.a["entries"].append({"attestation": record, "signatures": []})
            previous = canonical_hash(record)
        self.b = copy.deepcopy(self.a)
        self.pin = {"observer_epoch_pin_sha256": canonical_hash(self.e.pin),
                    "attestors_sha256": canonical_hash(self.attestors),
                    "terminal_sha256": previous, "minimum_checkpoint": 2, "quorum": 2}
        self.sign()

    def sign(self):
        self.pin["attestors_sha256"] = canonical_hash(self.attestors)
        for view in (self.a, self.b):
            previous = ZERO
            for record in view["entries"]:
                a = record["attestation"]
                a["previous_sha256"] = previous
                previous = canonical_hash(a)
                record["signatures"] = []
                for aid, key in self.keys.items():
                    stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                            "checkpoint_epoch": a["checkpoint_epoch"], "attestation_sha256": previous,
                            "observer_epoch_pin_sha256": self.pin["observer_epoch_pin_sha256"],
                            "attestors_sha256": self.pin["attestors_sha256"],
                            "quorum": self.pin["quorum"], "attestor_id": aid,
                            "decision": "HOLD", "authorization": "DENY"}
                    record["signatures"].append({"attestor_id": aid,
                        "signature_ed25519_hex": key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["view_a_sha256"] = canonical_hash(self.a)
        self.pin["view_b_sha256"] = canonical_hash(self.b)

    def check(self, real=False):
        e, b = self.e, self.e.b
        q = b.c
        w, tb = q.w, q.w.b
        t = tb.t
        ep, p = t.base, t.base.base
        c = p.c
        args = (c.left, c.lp, c.right, c.rp, c.head, c.receipts, c.trust,
                c.pin, p.history, p.sp, p.ip, ep.bindings, ep.pin,
                t.claims, t.trust, t.pin, tb.history, tb.sp, tb.cp,
                w.windows, w.pin, q.left, q.right, q.observers, q.pin,
                b.history, b.sp, b.pin, e.bindings, e.pin,
                self.a, self.b, self.attestors, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_independent_observer_epoch_attestation.assess_v77", return_value={
                    "observer_epoch_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "global_non_equivocation_verified",
                     "external_authority_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["epoch_attestation_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["epoch_attestation_valid"], result["errors"])
        self.assertEqual(result["checkpoints_verified"], 2)

    def test_real_signed_equivocation(self):
        self.b["entries"][0]["attestation"]["observer_epoch"] = 2
        self.sign()
        self.reject("conflicting_signed_attestation_views", True)

    def test_real_prior_failure(self):
        self.e.bindings["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.reject("v77_reverification_failed", True)

    def test_forgery(self):
        self.a["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("invalid_attestation_signature")

    def test_replay(self):
        self.a["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.a["entries"][0]["signatures"][0]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_attestation_signature")

    def test_duplicate_signer(self):
        sigs = self.a["entries"][0]["signatures"]
        sigs[1] = dict(sigs[0])
        self.repin()
        self.reject("invalid_attestation_signer")

    def test_missing_quorum(self):
        self.a["entries"][0]["signatures"].pop()
        self.repin()
        self.reject("invalid_attestation_record")

    def test_missing_checkpoint(self):
        self.b["entries"].pop()
        self.repin()
        self.reject("incomplete_attestation_view")

    def test_broken_link(self):
        self.b["entries"][1]["attestation"]["previous_sha256"] = ZERO
        self.repin()
        self.reject("invalid_attestation_chain")

    def test_terminal_substitution(self):
        self.pin["terminal_sha256"] = "f"*64
        self.reject("attestation_terminal_mismatch")

    def test_rollback(self):
        self.pin["minimum_checkpoint"] = 3
        self.reject("attestation_checkpoint_rollback")

    def test_wrong_binding_both_views(self):
        for view in (self.a, self.b):
            view["entries"][-1]["attestation"]["binding_sha256"] = "f"*64
        self.sign()
        self.pin["terminal_sha256"] = canonical_hash(self.a["entries"][-1]["attestation"])
        self.reject("attestation_binding_mismatch")

    def test_wrong_register_both_views(self):
        for view in (self.a, self.b):
            view["entries"][-1]["attestation"]["register_sha256"] = "f"*64
        self.sign()
        self.pin["terminal_sha256"] = canonical_hash(self.a["entries"][-1]["attestation"])
        self.reject("attestation_binding_mismatch")

    def test_wrong_epoch_both_views(self):
        for view in (self.a, self.b):
            view["entries"][-1]["attestation"]["observer_epoch"] = 1
        self.sign()
        self.pin["terminal_sha256"] = canonical_hash(self.a["entries"][-1]["attestation"])
        self.reject("attestation_binding_mismatch")

    def test_anchor_mismatch(self):
        self.pin["view_a_sha256"] = "f"*64
        self.reject("attestation_anchor_mismatch:view_a_sha256")

    def test_revoked_attestor(self):
        self.attestors["attestor-a"]["status"] = "revoked"
        self.sign()
        self.reject("invalid_attestor")

    def test_observer_org_overlap(self):
        self.attestors["attestor-a"]["organization_id"] = self.e.b.c.observers["observer-a"]["organization_id"]
        self.sign()
        self.reject("attestor_role_overlap")

    def test_temporal_domain_overlap(self):
        self.attestors["attestor-a"]["domain_id"] = self.e.b.c.w.b.t.trust["time-a"]["domain_id"]
        self.sign()
        self.reject("attestor_role_overlap")

    def test_historical_revoked_key_overlap(self):
        self.e.b.history["entries"][0]["register"]["revoked_keys"] = [
            self.attestors["attestor-a"]["public_key_hex"]]
        self.reject("attestor_role_overlap")

    def test_duplicate_attestor_key(self):
        self.attestors["attestor-a"]["public_key_hex"] = self.attestors["attestor-b"]["public_key_hex"]
        self.sign()
        self.reject("attestor_role_overlap")

    def test_boolean_quorum(self):
        self.pin["quorum"] = True
        self.reject("invalid_attestation_pin")


if __name__ == "__main__":
    unittest.main()
