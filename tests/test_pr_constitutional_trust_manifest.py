"""GO-20 v81.1: complete manifest coverage and real-chain regressions."""
import copy
import unittest
from unittest.mock import patch
import test_pr_integrated_attestation_succession as integrated
from pr_audit_integrity import canonical_hash
from pr_constitutional_trust_manifest import assess, INPUTS, ROLES, SCHEMA, POLICY_VERSION

FLAGS = ("trusted_time_verified", "global_non_equivocation_verified",
         "external_authority_verified", "merge_authorized", "deployment_authorized")


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.i = integrated.IntegratedAttestationTests("test_real_chain")
        self.addCleanup(self.i.doCleanups)
        self.i.setUp()
        i = self.i
        a = i.a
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
                a.a, a.b, a.attestors, a.pin, i.history, i.sp, i.pin)
        self.assertEqual(len(args), len(INPUTS))
        self.bundle = dict(zip(INPUTS, args))
        self.manifest = {"schema": SCHEMA, "repository": "Maurits-pixe/PALACO",
                         "policy_version": POLICY_VERSION, "decision": "HOLD",
                         "authorization": "DENY",
                         "input_sha256": {k: canonical_hash(v) for k, v in self.bundle.items()},
                         "role_sha256": {role: canonical_hash(self.bundle[name] if role == "custody"
                             else self.bundle[name]["entries"][-1]["register"])
                             for role, name in ROLES.items()}}
        self.pin = {"manifest_sha256": canonical_hash(self.manifest),
                    "minimum_policy_version": POLICY_VERSION}

    def repin(self):
        self.pin["manifest_sha256"] = canonical_hash(self.manifest)

    def check(self, real=False, override=None):
        expected = {"integrated_attestation_evidence_valid": True, "decision": "HOLD",
                    "authorization": "DENY", **dict.fromkeys(FLAGS, False)}
        if override is not None:
            expected.update(override)
        if real:
            result = assess(self.bundle, self.manifest, self.pin)
        else:
            with patch("pr_constitutional_trust_manifest.assess_v80", return_value=expected):
                result = assess(self.bundle, self.manifest, self.pin)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in FLAGS:
            self.assertIs(result[flag], False)
        return result

    def reject(self, error, real=False, override=None):
        result = self.check(real, override)
        self.assertFalse(result["constitutional_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_real_chain(self):
        result = self.check(True)
        self.assertTrue(result["constitutional_evidence_valid"], result["errors"])

    def test_real_reanchored_forgery(self):
        self.bundle["view_a"]["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.manifest["input_sha256"]["view_a"] = canonical_hash(self.bundle["view_a"])
        self.repin()
        self.reject("v80_reverification_failed", True)

    def test_all_input_mutations(self):
        for name in INPUTS:
            with self.subTest(name=name):
                original = self.bundle[name]
                if name in ("left", "right"):
                    self.bundle[name] = dict(original, schema="tampered")
                else:
                    self.bundle[name] = {"tampered": True}
                try:
                    self.reject("manifest_input_mismatch:" + name)
                finally:
                    self.bundle[name] = original

    def test_all_role_mutations(self):
        for role in ROLES:
            with self.subTest(role=role):
                original = self.manifest["role_sha256"][role]
                self.manifest["role_sha256"][role] = "f"*64
                self.repin()
                try:
                    self.reject("manifest_role_mismatch:" + role)
                finally:
                    self.manifest["role_sha256"][role] = original
                    self.repin()

    def test_missing_input(self):
        del self.bundle["left"]
        self.reject("incomplete_or_unknown_evidence_inputs")

    def test_unknown_input(self):
        self.bundle["extra"] = {}
        self.reject("incomplete_or_unknown_evidence_inputs")

    def test_missing_input_digest(self):
        del self.manifest["input_sha256"]["left"]
        self.repin()
        self.reject("invalid_manifest_input_coverage")

    def test_missing_role_digest(self):
        del self.manifest["role_sha256"]["custody"]
        self.repin()
        self.reject("invalid_manifest_role_coverage")

    def test_policy_rollback(self):
        self.manifest["policy_version"] = POLICY_VERSION - 1
        self.repin()
        self.reject("invalid_constitutional_manifest")

    def test_future_policy_floor(self):
        self.pin["minimum_policy_version"] = POLICY_VERSION + 1
        self.reject("invalid_constitutional_pin_or_policy_floor")

    def test_boolean_policy_floor(self):
        self.pin["minimum_policy_version"] = True
        self.reject("invalid_constitutional_pin_or_policy_floor")

    def test_manifest_substitution(self):
        self.pin["manifest_sha256"] = "f"*64
        self.reject("constitutional_manifest_anchor_mismatch")

    def test_wrong_repository(self):
        self.manifest["repository"] = "other/repo"
        self.repin()
        self.reject("invalid_constitutional_manifest")

    def test_prior_partial_verdict(self):
        self.reject("v80_reverification_failed", override={"integrated_attestation_evidence_valid": False})

    def test_prior_authorization(self):
        self.reject("v80_reverification_failed", override={"authorization": "ALLOW"})

    def test_prior_unsafe_flags(self):
        for flag in FLAGS:
            with self.subTest(flag=flag):
                self.reject("v80_reverification_failed", override={flag: True})

    def test_prior_missing_flag(self):
        with patch("pr_constitutional_trust_manifest.assess_v80", return_value={
                "integrated_attestation_evidence_valid": True, "decision": "HOLD",
                "authorization": "DENY"}):
            result = assess(self.bundle, self.manifest, self.pin)
        self.assertFalse(result["constitutional_evidence_valid"])
        self.assertIn("v80_reverification_failed", result["errors"])


if __name__ == "__main__":
    unittest.main()
