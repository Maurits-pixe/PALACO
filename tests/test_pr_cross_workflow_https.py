import unittest
from unittest.mock import patch, MagicMock
from email.message import Message

from scripts.pr_cross_workflow_https import GitHubReadOnlyTransport, TransportError


class HttpsTransportTests(unittest.TestCase):
    def setUp(self):
        self.transport = GitHubReadOnlyTransport("test-token")
        self.path = "/repos/Maurits-pixe/PALACO/actions/jobs/11"
        self.patcher = patch("scripts.pr_cross_workflow_https.http.client.HTTPSConnection")
        self.factory = self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.conn = self.factory.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.headers = Message()
        self.response.getheader.side_effect = lambda name, default=None: self.response.headers.get(name, default)
        self.response.read.return_value = b'{"id":11}'

    def test_metadata(self):
        self.assertEqual(self.transport.get_json(self.path), {"id": 11})
        self.assertEqual(self.factory.call_args.args, ("api.github.com", 443))
        self.assertEqual(self.conn.request.call_args.args, ("GET", self.path))
        self.assertEqual(self.conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer test-token")
        self.conn.close.assert_called_once()

    def test_invalid_paths(self):
        for path in ("https://api.github.com/test", self.path+"/../12", self.path+"?x=1", "/repos/other/repo/actions/jobs/11"):
            with self.subTest(path=path), self.assertRaises(TransportError):
                self.transport.get_json(path)
        self.factory.assert_not_called()

    def test_redirect_denied(self):
        self.response.status = 302
        self.response.headers["Location"] = "https://example.com/log"
        with self.assertRaises(TransportError):
            self.transport.get_log(self.path+"/logs", 100)
        self.factory.assert_called_once()
        self.conn.close.assert_called_once()

    def test_oversize(self):
        self.response.read.return_value = b"x"*101
        with self.assertRaises(TransportError):
            self.transport.get_log(self.path+"/logs", 100)
        self.response.read.assert_called_once_with(101)

    def test_duplicate_content_length(self):
        self.response.headers["Content-Length"] = "9"
        self.response.headers["Content-Length"] = "9"
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)
        self.response.read.assert_not_called()

    def test_truncated_body(self):
        self.response.headers["Content-Length"] = "100"
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)

    def test_encoded_body(self):
        self.response.headers["Content-Encoding"] = "gzip"
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)

    def test_transport_failure(self):
        self.conn.request.side_effect = OSError("network failure")
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)
        self.conn.close.assert_called_once()

    def test_invalid_json(self):
        self.response.read.return_value = b"{"
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)

    def test_invalid_configuration(self):
        for token, timeout in [("", 15), ("bad\nheader", 15), ("ok", True), ("ok", 31)]:
            with self.subTest(token=token, timeout=timeout), self.assertRaises(TransportError):
                GitHubReadOnlyTransport(token, timeout)

    def test_invalid_limit(self):
        with self.assertRaises(TransportError):
            self.transport.get_log(self.path+"/logs", 0)
        self.factory.assert_not_called()

    def test_transfer_encoding_conflict(self):
        self.response.headers["Content-Length"] = "9"
        self.response.headers["Transfer-Encoding"] = "chunked"
        with self.assertRaises(TransportError):
            self.transport.get_json(self.path)

if __name__ == "__main__":
    unittest.main()
