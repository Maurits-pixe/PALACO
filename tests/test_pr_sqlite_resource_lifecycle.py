"""GO-20 v82.3: deterministic SQLite resource lifecycle fault injection."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pr_challenge_lifecycle_ledger import ChallengeLedger
from pr_replay_sqlite_harness import DisposableSQLiteReplay

REAL_CONNECT = sqlite3.connect


class TrackedConnection(sqlite3.Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.close_calls = 0
        self.fail_prefix = None

    def execute(self, sql, *args, **kwargs):
        if self.fail_prefix and sql.startswith(self.fail_prefix):
            raise sqlite3.OperationalError("injected SQL failure")
        return super().execute(sql, *args, **kwargs)

    def executescript(self, sql, *args, **kwargs):
        if self.fail_prefix == "DDL":
            raise sqlite3.OperationalError("injected DDL failure")
        return super().executescript(sql, *args, **kwargs)

    def close(self):
        self.close_calls += 1
        return super().close()


class ResourceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "ledger.sqlite3"
        self.connections = []
        self.failure = None
        self.addCleanup(self.cleanup_connections)

    def cleanup_connections(self):
        for conn in self.connections:
            if not conn.close_calls:
                conn.close()

    def connect(self, *args, **kwargs):
        conn = REAL_CONNECT(*args, factory=TrackedConnection, **kwargs)
        conn.fail_prefix = self.failure
        self.connections.append(conn)
        return conn

    def assert_closed(self):
        self.assertTrue(self.connections)
        for conn in self.connections:
            self.assertEqual(conn.close_calls, 1)
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_ledger_initialization_closes(self):
        with patch("pr_challenge_lifecycle_ledger.sqlite3.connect", side_effect=self.connect):
            ChallengeLedger(self.path)
        self.assert_closed()

    def test_ledger_inspection_closes(self):
        with patch("pr_challenge_lifecycle_ledger.sqlite3.connect", side_effect=self.connect):
            ledger = ChallengeLedger(self.path)
            self.assertIsNone(ledger.inspect("a"*64))
        self.assertEqual(len(self.connections), 2)
        self.assert_closed()

    def test_ledger_configuration_failures_close(self):
        for prefix in ("PRAGMA busy_timeout", "PRAGMA journal_mode", "PRAGMA synchronous"):
            with self.subTest(prefix=prefix):
                self.failure = prefix
                with patch("pr_challenge_lifecycle_ledger.sqlite3.connect", side_effect=self.connect):
                    with self.assertRaises(sqlite3.OperationalError):
                        ChallengeLedger(self.path)
        self.assertEqual(len(self.connections), 3)
        self.assert_closed()

    def test_ledger_ddl_failure_closes(self):
        self.failure = "DDL"
        with patch("pr_challenge_lifecycle_ledger.sqlite3.connect", side_effect=self.connect):
            with self.assertRaises(sqlite3.OperationalError):
                ChallengeLedger(self.path)
        self.assert_closed()

    def test_ledger_inspection_failure_closes(self):
        with patch("pr_challenge_lifecycle_ledger.sqlite3.connect", side_effect=self.connect):
            ledger = ChallengeLedger(self.path)
            self.failure = "SELECT state"
            with self.assertRaises(sqlite3.OperationalError):
                ledger.inspect("a"*64)
        self.assert_closed()

    def test_replay_configuration_failure_closes(self):
        # Construct a minimal harness solely to exercise its connection factory.
        harness = DisposableSQLiteReplay.__new__(DisposableSQLiteReplay)
        harness._database = self.path
        self.failure = "PRAGMA busy_timeout"
        with patch("pr_replay_sqlite_harness.sqlite3.connect", side_effect=self.connect):
            with self.assertRaises(sqlite3.OperationalError):
                harness._connect()
        self.assert_closed()

    def test_replay_read_connections_close(self):
        with patch("pr_replay_sqlite_harness.sqlite3.connect", side_effect=self.connect):
            with DisposableSQLiteReplay({"synthetic": True}) as harness:
                self.assertEqual(harness.snapshot(), {"synthetic": True})
                self.assertEqual(harness.receipts(), [])
        self.assertEqual(len(self.connections), 3)
        self.assert_closed()

    def test_replay_snapshot_failure_closes(self):
        with patch("pr_replay_sqlite_harness.sqlite3.connect", side_effect=self.connect):
            with DisposableSQLiteReplay({"synthetic": True}) as harness:
                self.failure = "SELECT body"
                with self.assertRaises(sqlite3.OperationalError):
                    harness.snapshot()
        self.assert_closed()


if __name__ == "__main__":
    unittest.main()
