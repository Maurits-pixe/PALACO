"""GO-20 v80.1: integrated attestation authority regression suite."""
import copy
import unittest
from unittest.mock import patch
import test_pr_independent_observer_epoch_attestation as prior
from pr_audit_integrity import canonical_hash
from pr_attestation_authority_succession import SCHEMA, STATEMENT, ZERO
from pr_integrated_attestation_succession import assess
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class IntegratedAttestationTests(unittest.TestCase):
    def setUp(self):
        self.a = prior.EpochAttestationTests("test_real_chain")
        self.addCleanup(self.a.doCleanups)
        self.a.setUp()
        members = {aid: {k: v[k] for k in ("public_key_hex", "organization_id", "domain_id")}
                   for aid, v in self.a.attestors.items()}
        reg = {"epoch": 1, "previous_sha256": ZERO, "quorum": 2,
               "members": members, "revoked_keys": []}
        self.history = {"schema": SCHEMA, "entries": [{"register": reg, "signatures": []}]}
        self.repin()

    def repin(self):
        entries = self.history["entries"]
        self.sp = {"genesis_sha256": canonical_hash(entries[0]["register"]),
                   "terminal_sha256": canonical_hash(entries[-1]["register"]),
                   "minimum_epoch": len(entries), "minimum_quorum": 2}
        self.pin = {"attestation_history_sha256": canonical_hash(self.history),
                    "attestation_succession_pin_sha256": canonical_hash(self.sp),
                    "attestation_pin_sha256": canonical_hash(self.a.pin),
                    "observer_epoch_pin_sha256": canonical_hash(self.a.e.pin)}

    def rotate(self, reg):
        previous = self.history["entries"][-1]["register"]
        reg = copy.deepcopy(reg)
        reg["epoch"] = previous["epoch"] + 1
        reg["previous_sha256"] = canonical_hash(previous)
        sigs = []
        for aid, key in self.a.keys.items():
            stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "epoch": reg["epoch"], "previous_sha256": reg["previous_sha256"],
                    "register_sha256": canonical_hash(reg), "attestor_id": aid,
                    "decision": "HOLD", "authorization": "DENY"}
            sigs.append({"attestor_id": aid, "signature_ed25519_hex":
                         key.sign(bytes.fromhex(canonical_hash(stmt))).hex()})
        self.history["entries"].append({"register": reg, "signatures": sigs})
        self.repin()

    def check(self, real=False):
        a = self.a
        e, b = a.e, a.e.b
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
                a.a, a.b, a.attestors, a.pin, self.history, self.sp, self.pin)
        if real:
            result = assess(*args)
        else:
            with patch("pr_integrated_attestation_succession.assess_v78", return_value={
                    "epoch_attestation_valid": True, "decision": "HOLD", "authorization": "DENY"}):
                result = assess(*args)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "global_non_equivocation_verified",
                     "external_authority_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False):
        result = self.check(real)
        self.assertFalse(result["integrated_attestation_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["integrated_attestation_evidence_valid"], result["errors"])

    def test_real_signed_equivocation(self):
        self.a.b["entries"][0]["attestation"]["observer_epoch"] = 2
        self.a.sign()
        self.repin()
        self.reject("v78_reverification_failed", True)

    def test_real_signed_successor(self):
        self.rotate(self.history["entries"][0]["register"])
        result = self.check(True)
        self.assertTrue(result["integrated_attestation_evidence_valid"], result["errors"])

    def test_real_successor_forgery(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"][-1]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.repin()
        self.reject("v79_reverification_failed", True)

    def test_terminal_rollback(self):
        self.rotate(self.history["entries"][0]["register"])
        self.history["entries"].pop()
        self.pin["attestation_history_sha256"] = canonical_hash(self.history)
        self.reject("v79_reverification_failed")

    def test_all_anchor_fields(self):
        for field in tuple(self.pin):
            with self.subTest(field=field):
                original = self.pin[field]
                self.pin[field] = "f"*64
                try:
                    self.reject("integrated_attestation_anchor_mismatch:" + field)
                finally:
                    self.pin[field] = original

    def test_boolean_pin(self):
        self.pin["attestation_pin_sha256"] = True
        self.reject("invalid_integrated_attestation_pin")

    def test_identity_conflict(self):
        self.history["entries"][0]["register"]["members"]["attestor-a"]["domain_id"] = "changed"
        self.repin()
        self.reject("attestor_not_currently_authorized")

    def new_member(self):
        key = Ed25519PrivateKey.generate()
        return {"public_key_hex": key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex(), "organization_id": "org-extra-attestor",
            "domain_id": "domain-extra-attestor"}

    def test_quorum_floor(self):
        reg = self.history["entries"][0]["register"]
        reg["members"]["extra"] = self.new_member()
        reg["quorum"] = 3
        self.repin()
        self.reject("attestation_quorum_below_authority_floor")

    def test_retired_attestor(self):
        reg = copy.deepcopy(self.history["entries"][0]["register"])
        removed = reg["members"].pop("attestor-a")
        reg["members"]["extra"] = self.new_member()
        reg["revoked_keys"] = [removed["public_key_hex"]]
        self.rotate(reg)
        self.reject("attestor_not_currently_authorized", True)

    def test_historical_revoked_key_overlap(self):
        reg = self.history["entries"][0]["register"]
        reg["revoked_keys"] = [self.a.e.b.c.observers["observer-a"]["public_key_hex"]]
        self.repin()
        self.reject("historical_attestor_key_overlap")

    def test_retired_attestor_org_overlap(self):
        reg = self.history["entries"][0]["register"]
        extra = self.new_member()
        extra["organization_id"] = self.a.e.b.c.observers["observer-a"]["organization_id"]
        reg["members"]["extra"] = extra
        terminal = copy.deepcopy(reg)
        del terminal["members"]["extra"]
        terminal["revoked_keys"] = [extra["public_key_hex"]]
        self.rotate(terminal)
        self.reject("historical_attestor_role_overlap", True)

    def test_cross_role_overlap(self):
        t = self.a.e.b.c.w.b.t
        p = t.base.base
        roles = [next(iter(p.c.trust.values())),
                 next(iter(p.history["entries"][0]["register"]["members"].values())),
                 t.trust["time-a"], self.a.e.b.c.observers["observer-a"]]
        reg = self.history["entries"][0]["register"]
        for role in roles:
            for field in ("public_key_hex", "organization_id", "domain_id"):
                with self.subTest(field=field, role=role["organization_id"]):
                    extra = self.new_member()
                    extra[field] = role[field]
                    reg["members"]["extra"] = extra
                    self.repin()
                    self.reject("historical_attestor_role_overlap")
        del reg["members"]["extra"]

    def test_invalid_prior_authorization(self):
        with patch("pr_integrated_attestation_succession.assess_v78", return_value={
                "epoch_attestation_valid": True, "decision": "HOLD", "authorization": "ALLOW"}):
            self.reject("v78_reverification_failed", True)


if __name__ == "__main__":
    unittest.main()
