import hashlib
import json
import unittest

from scripts.pr_cross_workflow_anchored import assess_anchored, PREFIX
from scripts.pr_cross_workflow_retrieval import WORKFLOWS
from scripts.pr_cross_workflow_evidence import REPOSITORY


class AnchoredTests(unittest.TestCase):
    def setUp(self):
        self.pin = {
            "repository": REPOSITORY, "commit": "a"*40, "tree": "b"*40,
            "sources": {
                "go18/advisory-evaluation": {"run_id": 1, "job_id": 11},
                "go20/advisory-tests": {"run_id": 2, "job_id": 12},
                "go20/disposable-postgres": {"run_id": 2, "job_id": 13},
                "postgres/resolution": {"run_id": 3, "job_id": 14},
            },
        }
        self.anchor = {"pin_sha256": self.pin_digest(), "sources": {}}
        self.data, self.logs, self.calls = {}, {}, []
        for role, source in self.pin["sources"].items():
            rid, jid = source["run_id"], source["job_id"]
            self.data[PREFIX + "runs/" + str(rid)] = {
                "id": rid, "head_sha": self.pin["commit"], "status": "completed",
                "conclusion": "success", "path": ".github/workflows/" + WORKFLOWS[role],
                "repository": {"full_name": REPOSITORY},
                "head_repository": {"full_name": REPOSITORY}, "run_attempt": 2,
            }
            self.data[PREFIX + "jobs/" + str(jid)] = {
                "id": jid, "run_id": rid, "name": role.split("/")[1],
                "status": "completed", "conclusion": "success", "run_attempt": 2,
            }
            log = ("subject_commit=" + self.pin["commit"] + "\nsubject_tree=" +
                   self.pin["tree"] + "\njob=" + str(jid) + "\n").encode()
            self.logs[PREFIX + "jobs/" + str(jid) + "/logs"] = log
            self.anchor["sources"][role] = {
                "run_attempt": 2, "log_sha256": hashlib.sha256(log).hexdigest(),
            }
        self.role = "go18/advisory-evaluation"
        self.run = PREFIX + "runs/1"
        self.job = PREFIX + "jobs/11"
        self.log = self.job + "/logs"

    def pin_digest(self):
        return hashlib.sha256(json.dumps(self.pin, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()

    def get_json(self, path):
        self.calls.append(path)
        return self.data[path]

    def get_log(self, path, limit):
        self.calls.append(path)
        return self.logs[path]

    def assess(self):
        return assess_anchored(self.pin, self.anchor, self.get_json, self.get_log)

    def rejected(self):
        result = self.assess()
        self.assertFalse(result["evidence_consistent"])
        self.assertFalse(result["digest_binding_verified"])
        self.assertEqual(result["authorization"], "DENY")
        self.assertFalse(result["external_provenance_verified"])
        self.assertFalse(result["merge_authorized"])
        self.assertFalse(result["deployment_authorized"])
        self.assertTrue(result["errors"])

    def test_exact_binding(self):
        result = self.assess()
        self.assertTrue(result["digest_binding_verified"])
        self.assertTrue(result["evidence_consistent"])
        self.assertEqual(result["sources_verified"], 4)
        self.assertEqual(result["authorization"], "DENY")
        self.assertFalse(result["external_provenance_verified"])

    def test_modified_log(self):
        self.logs[self.log] += b"tampered"
        self.rejected()

    def test_replayed_other_job_log(self):
        self.logs[self.log] = self.logs[PREFIX + "jobs/12/logs"]
        self.rejected()

    def test_old_run_attempt(self):
        self.data[self.run]["run_attempt"] = 1
        self.rejected()

    def test_old_job_attempt(self):
        self.data[self.job]["run_attempt"] = 1
        self.rejected()

    def test_missing_attempt(self):
        del self.data[self.job]["run_attempt"]
        self.rejected()

    def test_boolean_attempt(self):
        self.data[self.job]["run_attempt"] = True
        self.rejected()

    def test_conflicting_go20_attempts(self):
        self.anchor["sources"]["go20/advisory-tests"]["run_attempt"] = 3
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_modified_pin(self):
        self.pin["tree"] = "c"*40
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_missing_anchor(self):
        del self.anchor["sources"][self.role]
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_invalid_digest(self):
        self.anchor["sources"][self.role]["log_sha256"] = "z"*64
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_duplicate_job(self):
        self.pin["sources"]["postgres/resolution"]["job_id"] = 11
        self.anchor["pin_sha256"] = self.pin_digest()
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_matching_hash_cannot_bypass_subject_validation(self):
        self.logs[self.log] = b"subject_commit=" + b"c"*40 + b"\nsubject_tree=" + b"b"*40 + b"\n"
        self.anchor["sources"][self.role]["log_sha256"] = hashlib.sha256(self.logs[self.log]).hexdigest()
        self.rejected()


if __name__ == "__main__":
    unittest.main()
