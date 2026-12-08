import copy
import unittest

from scripts.pr_cross_workflow_retrieval import retrieve, MAX_LOG, WORKFLOWS
from scripts.pr_cross_workflow_evidence import REPOSITORY


class RetrievalTests(unittest.TestCase):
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
        self.data = {}
        self.logs = {}
        self.calls = []
        prefix = "/repos/" + REPOSITORY + "/actions/"
        for role, source in self.pin["sources"].items():
            rid, jid = source["run_id"], source["job_id"]
            self.data[prefix + "runs/" + str(rid)] = {
                "id": rid, "head_sha": self.pin["commit"], "status": "completed",
                "conclusion": "success", "path": ".github/workflows/" + WORKFLOWS[role],
                "repository": {"full_name": REPOSITORY},
                "head_repository": {"full_name": REPOSITORY},
            }
            self.data[prefix + "jobs/" + str(jid)] = {
                "id": jid, "run_id": rid, "name": role.split("/")[1],
                "status": "completed", "conclusion": "success",
            }
            self.logs[prefix + "jobs/" + str(jid) + "/logs"] = (
                "2026-12-08T06:14:11.0244355Z subject_commit=" + self.pin["commit"] + "\n"
                "2026-12-08T06:14:11.0244952Z subject_tree=" + self.pin["tree"] + "\n"
            ).encode()
        self.run_path = prefix + "runs/1"
        self.job_path = prefix + "jobs/11"
        self.log_path = self.job_path + "/logs"

    def get_json(self, path):
        self.calls.append(path)
        return self.data[path]

    def get_log(self, path, limit):
        self.calls.append(path)
        self.assertEqual(limit, MAX_LOG)
        return self.logs[path]

    def assess(self):
        return retrieve(self.pin, self.get_json, self.get_log)

    def rejected(self):
        result = self.assess()
        self.assertFalse(result["evidence_consistent"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["authorization"], "DENY")
        self.assertFalse(result["external_provenance_verified"])

    def test_exact_metadata_and_logs(self):
        result = self.assess()
        self.assertTrue(result["evidence_consistent"])
        self.assertEqual(result["sources_verified"], 4)
        self.assertFalse(result["external_provenance_verified"])
        self.assertEqual(len(self.calls), 11)

    def test_run_metadata_tampering(self):
        original = copy.deepcopy(self.data[self.run_path])
        for key, value in [("id", 99), ("head_sha", "c"*40), ("status", "queued"),
                           ("conclusion", "failure"), ("path", "other.yml"),
                           ("repository", {"full_name": "other/repo"}),
                           ("head_repository", {"full_name": "other/repo"})]:
            with self.subTest(key=key):
                self.data[self.run_path] = dict(original, **{key: value})
                self.rejected()

    def test_job_metadata_tampering(self):
        original = copy.deepcopy(self.data[self.job_path])
        for key, value in [("id", 99), ("run_id", 9), ("name", "wrong"),
                           ("status", "in_progress"), ("conclusion", "skipped")]:
            with self.subTest(key=key):
                self.data[self.job_path] = dict(original, **{key: value})
                self.rejected()

    def test_conflicting_commit(self):
        self.logs[self.log_path] += b"subject_commit=" + b"c"*40 + b"\n"
        self.rejected()

    def test_conflicting_tree(self):
        self.logs[self.log_path] += b"subject_tree=" + b"c"*40 + b"\n"
        self.rejected()

    def test_missing_tree(self):
        self.logs[self.log_path] = b"subject_commit=" + b"a"*40 + b"\n"
        self.rejected()

    def test_oversize(self):
        self.logs[self.log_path] = b"x"*(MAX_LOG+1)
        self.rejected()

    def test_invalid_utf8(self):
        self.logs[self.log_path] += b"\xff"
        self.rejected()

    def test_transport_failure(self):
        del self.logs[self.log_path]
        self.rejected()

    def test_invalid_pin_before_transport(self):
        self.pin["sources"]["go18/advisory-evaluation"]["job_id"] = "1/../../"
        self.rejected()
        self.assertEqual(self.calls, [])

    def test_command_echo_not_accepted(self):
        self.logs[self.log_path] = (
            "printf 'subject_commit=" + self.pin["commit"] + "'\n"
            "printf 'subject_tree=" + self.pin["tree"] + "'\n"
        ).encode()
        self.rejected()


if __name__ == "__main__":
    unittest.main()
