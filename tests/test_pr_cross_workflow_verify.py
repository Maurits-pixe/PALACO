"""Exercise the unified entry point with real signatures and simulated I/O."""
import unittest
from unittest.mock import patch
import test_pr_cross_workflow_epoch as epoch_fixture
from scripts.pr_cross_workflow_verify import verify_candidate


class UnifiedVerificationTests(unittest.TestCase):
    def setUp(self):
        self.epoch = epoch_fixture.EpochBindingTests()
        self.epoch.setUp()
        self.fixture = self.epoch.f.f.fixture
        self.patcher = patch("scripts.pr_cross_workflow_verify.GitHubReadOnlyTransport")
        self.factory = self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.transport = self.factory.return_value
        self.transport.get_json.side_effect = self.fixture.get_json
        self.transport.get_log.side_effect = self.fixture.get_log

    def assess(self):
        e = self.epoch
        return verify_candidate(self.fixture.pin, self.fixture.anchor, e.f.history,
                                e.f.history_pin, e.external, e.signatures,
                                token="test-token", download_hosts=("example.actions.githubusercontent.com",),
                                timeout=10)

    def rejected(self):
        result = self.assess()
        self.assertFalse(result["epoch_binding_valid"])
        self.assertFalse(result["evidence_consistent"])
        self.assertEqual(result["decision"], "HOLD")
        self.assertEqual(result["authorization"], "DENY")
        for field in ("external_provenance_verified", "merge_authorized", "deployment_authorized"):
            self.assertIs(result[field], False)
        self.assertTrue(result["errors"])

    def test_complete_chain(self):
        result = self.assess()
        self.assertTrue(result["epoch_binding_valid"])
        self.assertTrue(result["digest_binding_verified"])
        self.assertEqual(result["sources_verified"], 4)
        self.assertEqual(result["signatures_verified"], 2)
        self.assertEqual(result["authorization"], "DENY")
        self.assertFalse(result["external_provenance_verified"])
        self.factory.assert_called_once_with("test-token", timeout=10,
            download_hosts=("example.actions.githubusercontent.com",))
        self.assertEqual(self.transport.get_json.call_count, 7)
        self.assertEqual(self.transport.get_log.call_count, 4)

    def test_invalid_signature_no_io(self):
        self.epoch.signatures[0]["signature_ed25519_hex"] = "0"*128
        self.rejected()
        self.transport.get_json.assert_not_called()
        self.transport.get_log.assert_not_called()

    def test_epoch_replay_no_io(self):
        self.epoch.advance_unchanged()
        self.rejected()
        self.transport.get_json.assert_not_called()
        self.transport.get_log.assert_not_called()

    def test_wrong_history_pin_no_io(self):
        self.epoch.external["history_pin_sha256"] = "c"*64
        self.rejected()
        self.transport.get_json.assert_not_called()
        self.transport.get_log.assert_not_called()

    def test_modified_log(self):
        self.fixture.logs[self.fixture.log] += b"tampered"
        self.rejected()

    def test_old_attempt(self):
        self.fixture.data[self.fixture.run]["run_attempt"] = 1
        self.rejected()

    def test_metadata_transport_failure(self):
        self.transport.get_json.side_effect = OSError("network")
        self.rejected()

    def test_log_transport_failure(self):
        self.transport.get_log.side_effect = OSError("network")
        self.rejected()

    def test_transport_constructor_failure(self):
        self.factory.side_effect = ValueError("configuration")
        self.rejected()
        self.transport.get_json.assert_not_called()
        self.transport.get_log.assert_not_called()


if __name__ == "__main__":
    unittest.main()
