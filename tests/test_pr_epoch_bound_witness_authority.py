"""GO-20 v69.1: real epoch signatures and isolated integration boundary."""
import copy
import unittest
from unittest.mock import patch
import test_pr_witness_authority_succession as succession
from pr_audit_integrity import canonical_hash
from pr_epoch_bound_witness_authority import assess, SCHEMA, STATEMENT


class EpochTests(unittest.TestCase):
    def setUp(self):
        fixture = succession.SuccessionTests("test_valid_rotation")
        fixture.setUp()
        self.fixture = fixture
        # Both epochs contain b; use the complete active roster per epoch.
        self.history = fixture.history
        self.sp = fixture.pin()
        self.ip = {"fixture": "integrated"}
        self.left = {"rounds": []}
        for i, entry in enumerate(self.history["entries"]):
            reg = entry["register"]
            members = {k: dict(v, status="active") for k, v in reg["members"].items()}
            self.left["rounds"].append({"round": 60+i, "evidence": {
                "witness_trust": {"members": members},
                "independent_pin": {"quorum": 2}}})
        self.right = copy.deepcopy(self.left)
        self.bindings = {"schema": SCHEMA, "entries": [
            {"round": rec["round"], "epoch": i+1,
             "register_sha256": canonical_hash(self.history["entries"][i]["register"]),
             "round_sha256": canonical_hash(rec), "signatures": []}
            for i, rec in enumerate(self.left["rounds"])]}
        self.pin = {"integration_pin_sha256": canonical_hash(self.ip),
                    "minimum_epoch": 1, "bindings_sha256": ""}
        self.sign(0, ["a", "b"])
        self.sign(1, ["b", "c"])
        mock = patch("pr_epoch_bound_witness_authority.assess_v68", return_value={
            "integrated_evidence_valid": True, "decision": "HOLD", "authorization": "DENY"})
        self.prior = mock.start()
        self.addCleanup(mock.stop)

    def sign(self, index, signers):
        entry = self.bindings["entries"][index]
        entry["signatures"] = []
        for wid in signers:
            stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                    "round": entry["round"], "epoch": entry["epoch"],
                    "register_sha256": entry["register_sha256"],
                    "round_sha256": entry["round_sha256"],
                    "integration_pin_sha256": self.pin["integration_pin_sha256"],
                    "witness_id": wid, "decision": "HOLD", "authorization": "DENY"}
            entry["signatures"].append({"witness_id": wid,
                "signature_ed25519_hex": self.fixture.keys[wid].sign(
                    bytes.fromhex(canonical_hash(stmt))).hex()})
        self.repin()

    def repin(self):
        self.pin["bindings_sha256"] = canonical_hash(self.bindings)

    def check(self):
        result = assess(self.left, {}, self.right, {}, {}, {}, {}, {},
                        self.history, self.sp, self.ip, self.bindings, self.pin)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        for flag in ("trusted_time_verified", "external_authority_verified",
                     "merge_authorized", "deployment_authorized"):
            self.assertIs(result[flag], False)
        return result

    def reject(self, error):
        result = self.check()
        self.assertFalse(result["epoch_evidence_valid"])
        self.assertIn(error, result["errors"])

    def test_valid_epoch_signatures(self):
        result = self.check()
        self.assertTrue(result["epoch_evidence_valid"], result["errors"])
        self.assertEqual(result["rounds_verified"], 2)
        self.prior.assert_called_once()

    def test_prior_failure(self):
        self.prior.return_value["integrated_evidence_valid"] = False
        self.reject("v68_reverification_failed")

    def test_unpinned_binding(self):
        self.bindings["entries"][0]["epoch"] = 2
        self.reject("epoch_anchor_mismatch")

    def test_wrong_register(self):
        self.bindings["entries"][0]["register_sha256"] = "f"*64
        self.sign(0, ["a", "b"])
        self.reject("epoch_register_mismatch")

    def test_rollback(self):
        self.bindings["entries"][0]["epoch"] = 2
        self.bindings["entries"][0]["register_sha256"] = canonical_hash(
            self.history["entries"][1]["register"])
        self.left["rounds"][0]["evidence"]["witness_trust"] = copy.deepcopy(
            self.left["rounds"][1]["evidence"]["witness_trust"])
        self.bindings["entries"][0]["round_sha256"] = canonical_hash(self.left["rounds"][0])
        self.sign(0, ["b", "c"])
        self.bindings["entries"][1]["epoch"] = 1
        self.sign(1, ["a", "b"])
        self.reject("invalid_round_or_epoch_binding")

    def test_retroactive_witness(self):
        self.left["rounds"][0]["evidence"]["witness_trust"]["members"]["c"] = dict(
            self.fixture.members["c"], status="active")
        self.bindings["entries"][0]["round_sha256"] = canonical_hash(self.left["rounds"][0])
        self.sign(0, ["a", "b"])
        self.reject("witness_not_authorized_in_epoch")

    def test_historical_quorum(self):
        self.left["rounds"][0]["evidence"]["independent_pin"]["quorum"] = 1
        self.bindings["entries"][0]["round_sha256"] = canonical_hash(self.left["rounds"][0])
        self.sign(0, ["a", "b"])
        self.reject("historical_quorum_below_floor")

    def test_duplicate_signer(self):
        self.sign(0, ["a", "a"])
        self.reject("invalid_epoch_signer")

    def test_revoked_signer(self):
        self.sign(1, ["a", "b"])
        self.reject("invalid_epoch_signer")

    def test_signature_replay(self):
        self.bindings["entries"][1]["signatures"][0]["signature_ed25519_hex"] = (
            self.bindings["entries"][0]["signatures"][1]["signature_ed25519_hex"])
        self.repin()
        self.reject("invalid_epoch_signature")

    def test_boolean_epoch(self):
        self.bindings["entries"][0]["epoch"] = True
        self.repin()
        self.reject("invalid_round_or_epoch_binding")

    def test_round_substitution(self):
        self.bindings["entries"][0]["round_sha256"] = "f"*64
        self.sign(0, ["a", "b"])
        self.reject("invalid_round_or_epoch_binding")

    def test_epoch_floor(self):
        self.pin["minimum_epoch"] = 2
        self.reject("invalid_round_or_epoch_binding")

    def test_incomplete_coverage(self):
        self.left["rounds"].append(copy.deepcopy(self.left["rounds"][-1]))
        self.reject("incomplete_epoch_coverage")


class FullEpochChainTests(unittest.TestCase):
    def setUp(self):
        import test_pr_integrated_authority_custody as integrated
        self.base = integrated.IntegratedTests("test_full_chain")
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        b = self.base
        self.fixture = b.c.publication_fixture.base
        self.bindings = {"schema": SCHEMA, "entries": []}
        reg = b.history["entries"][0]["register"]
        for rec in b.c.left["rounds"]:
            entry = {"round": rec["round"], "epoch": 1,
                     "register_sha256": canonical_hash(reg),
                     "round_sha256": canonical_hash(rec), "signatures": []}
            for wid in sorted(reg["members"])[:2]:
                stmt = {"schema": STATEMENT, "repository": "Maurits-pixe/PALACO",
                        "round": entry["round"], "epoch": entry["epoch"],
                        "register_sha256": entry["register_sha256"],
                        "round_sha256": entry["round_sha256"],
                        "integration_pin_sha256": canonical_hash(b.ip),
                        "witness_id": wid, "decision": "HOLD", "authorization": "DENY"}
                entry["signatures"].append({"witness_id": wid,
                    "signature_ed25519_hex": self.fixture.secrets[wid].sign(
                        bytes.fromhex(canonical_hash(stmt))).hex()})
            self.bindings["entries"].append(entry)
        self.pin = {"integration_pin_sha256": canonical_hash(b.ip),
                    "minimum_epoch": 1, "bindings_sha256": canonical_hash(self.bindings)}

    def check(self):
        b, c = self.base, self.base.c
        result = assess(c.left, c.lp, c.right, c.rp, c.head, c.receipts,
                        c.trust, c.pin, b.history, b.sp, b.ip, self.bindings, self.pin)
        self.assertEqual((result["decision"], result["authorization"]), ("HOLD", "DENY"))
        self.assertIs(result["trusted_time_verified"], False)
        return result

    def test_real_chain(self):
        result = self.check()
        self.assertTrue(result["epoch_evidence_valid"], result["errors"])
        self.assertEqual(result["rounds_verified"], 2)

    def test_real_chain_forged_epoch_signature(self):
        self.bindings["entries"][0]["signatures"][0]["signature_ed25519_hex"] = "0"*128
        self.pin["bindings_sha256"] = canonical_hash(self.bindings)
        result = self.check()
        self.assertFalse(result["epoch_evidence_valid"])
        self.assertIn("invalid_epoch_signature", result["errors"])


if __name__ == "__main__":
    unittest.main()
