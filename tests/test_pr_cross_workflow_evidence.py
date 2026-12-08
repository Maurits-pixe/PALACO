import copy
import unittest

from scripts.pr_cross_workflow_evidence import assess, REPOSITORY, ROLES


class CrossWorkflowEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.pin = {
            "repository": REPOSITORY, "commit": "a" * 40, "tree": "b" * 40,
            "sources": {
                "go18/advisory-evaluation": {"run_id": 1, "job_id": 11},
                "go20/advisory-tests": {"run_id": 2, "job_id": 12},
                "go20/disposable-postgres": {"run_id": 2, "job_id": 13},
                "postgres/resolution": {"run_id": 3, "job_id": 14},
            },
        }
        self.items = [
            {"role": role, "repository": REPOSITORY, "commit": self.pin["commit"],
             "tree": self.pin["tree"], "conclusion": "success", **source}
            for role, source in self.pin["sources"].items()
        ]

    def check_denied(self, result):
        self.assertFalse(result["evidence_consistent"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["decision"], "HOLD")
        self.assertEqual(result["authorization"], "DENY")
        for key in ("external_provenance_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[key], False)

    def test_exact_consistency(self):
        result = assess(self.items, self.pin)
        self.assertTrue(result["evidence_consistent"])
        self.assertEqual(result["sources_verified"], 4)
        self.assertEqual(result["authorization"], "DENY")
        self.assertFalse(result["external_provenance_verified"])
        self.assertFalse(result["merge_authorized"])
        self.assertFalse(result["deployment_authorized"])

    def test_order_independent(self):
        self.assertTrue(assess(list(reversed(self.items)), self.pin)["evidence_consistent"])

    def test_missing_source(self):
        self.check_denied(assess(self.items[:-1], self.pin))

    def test_duplicate_source(self):
        self.check_denied(assess(self.items[:-1] + [self.items[0]], self.pin))

    def test_mutated_observation_fields(self):
        for field, value in [
            ("commit", "c" * 40), ("tree", "c" * 40), ("repository", "other/repo"),
            ("conclusion", "failure"), ("conclusion", "skipped"),
            ("run_id", 9), ("job_id", 99), ("role", "unknown"),
            ("run_id", True), ("job_id", 2**63), ("commit", None),
        ]:
            with self.subTest(field=field, value=value):
                items = copy.deepcopy(self.items)
                items[0][field] = value
                self.check_denied(assess(items, self.pin))

    def test_extra_field(self):
        self.items[0]["authorization"] = "ALLOW"
        self.check_denied(assess(self.items, self.pin))

    def test_wrong_roster(self):
        del self.pin["sources"]["postgres/resolution"]
        self.check_denied(assess(self.items, self.pin))

    def test_duplicate_pinned_job(self):
        self.pin["sources"]["postgres/resolution"]["job_id"] = 11
        self.check_denied(assess(self.items, self.pin))

    def test_go20_split_run(self):
        self.pin["sources"]["go20/disposable-postgres"]["run_id"] = 4
        self.check_denied(assess(self.items, self.pin))

    def test_cross_workflow_run_collision(self):
        self.pin["sources"]["postgres/resolution"]["run_id"] = 1
        self.check_denied(assess(self.items, self.pin))

    def test_malformed_pin(self):
        for value in (None, [], {}, {"commit": "a" * 40}):
            self.check_denied(assess(self.items, value))


if __name__ == "__main__":
    unittest.main()
