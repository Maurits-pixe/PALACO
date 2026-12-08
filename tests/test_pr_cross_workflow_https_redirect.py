import unittest
from unittest.mock import patch, MagicMock
from email.message import Message

from scripts.pr_cross_workflow_https import GitHubReadOnlyTransport, TransportError

HOST = "example.actions.githubusercontent.com"
PATH = "/repos/Maurits-pixe/PALACO/actions/jobs/11/logs"
URL = "https://" + HOST + "/log?signature=example"


class RedirectIsolationTests(unittest.TestCase):
    def setUp(self):
        self.transport = GitHubReadOnlyTransport("test-token", download_hosts=(HOST,))
        self.patcher = patch("scripts.pr_cross_workflow_https.http.client.HTTPSConnection")
        self.factory = self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.api = MagicMock()
        self.download = MagicMock()
        self.factory.side_effect = [self.api, self.download]
        self.first = self.response(self.api, 302)
        self.first.headers["Location"] = URL
        self.second = self.response(self.download, 200)
        self.second.read.return_value = b"verified log"

    def response(self, connection, status):
        response = connection.getresponse.return_value
        response.status = status
        response.headers = Message()
        response.getheader.side_effect = lambda name, default=None: response.headers.get(name, default)
        return response

    def test_isolated_download(self):
        self.assertEqual(self.transport.get_log(PATH, 100), b"verified log")
        self.assertEqual(self.factory.call_args_list[1].args, (HOST, 443))
        self.assertEqual(self.download.request.call_args.args, ("GET", "/log?signature=example"))
        headers = self.download.request.call_args.kwargs["headers"]
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("X-GitHub-Api-Version", headers)
        self.assertNotIn("Cookie", headers)
        self.assertNotIn("Referer", headers)
        self.api.close.assert_called_once()
        self.download.close.assert_called_once()

    def test_unapproved_urls(self):
        for url in (
            "http://" + HOST + "/log?x=1",
            "https://evil.example/log?x=1",
            "https://" + HOST + ".evil.example/log?x=1",
            "https://other.actions.githubusercontent.com/log?x=1",
            "https://" + HOST + ":443/log?x=1",
            "https://user@" + HOST + "/log?x=1",
            "https://" + HOST + "//log?x=1",
            "https://" + HOST + "/log",
            URL + "#fragment",
            "/relative?x=1",
        ):
            with self.subTest(url=url):
                self.first.headers.replace_header("Location", url)
                with self.assertRaises(TransportError):
                    self.transport._redirect(self.first)
        self.factory.assert_not_called()

    def test_duplicate_location(self):
        self.first.headers["Location"] = URL
        with self.assertRaises(TransportError):
            self.transport.get_log(PATH, 100)
        self.factory.assert_called_once()

    def test_second_redirect_denied(self):
        self.second.status = 302
        self.second.headers["Location"] = URL
        with self.assertRaises(TransportError):
            self.transport.get_log(PATH, 100)
        self.assertEqual(self.factory.call_count, 2)
        self.download.close.assert_called_once()

    def test_metadata_redirect_denied(self):
        with self.assertRaises(TransportError):
            self.transport.get_json(PATH[:-5])
        self.factory.assert_called_once()

    def test_download_size_enforced(self):
        self.second.read.return_value = b"x"*101
        with self.assertRaises(TransportError):
            self.transport.get_log(PATH, 100)
        self.second.read.assert_called_once_with(101)

    def test_invalid_allowlists(self):
        for hosts in (["example.actions.githubusercontent.com"], ("*.actions.githubusercontent.com",),
                      ("api.github.com",), ("example.com",), ("localhost",),
                      ("example.actions.githubusercontent.com:443",)):
            with self.subTest(hosts=hosts), self.assertRaises(TransportError):
                GitHubReadOnlyTransport("test-token", download_hosts=hosts)

    def test_default_redirect_denied(self):
        with self.assertRaises(TransportError):
            GitHubReadOnlyTransport("test-token").get_log(PATH, 100)
        self.factory.assert_called_once()


if __name__ == "__main__":
    unittest.main()
