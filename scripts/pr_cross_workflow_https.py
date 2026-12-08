"""Read-only, bounded HTTPS transport for the GO-20 evidence adapter.

Redirects are deliberately disabled. GitHub log downloads that require a
redirect remain unavailable until a separately reviewed transport is supplied.
No trust or authorization decision is made by this transport.
"""
import json
import re
import ssl
import http.client

_API_HOST = "api.github.com"
_PATH = re.compile(r"/repos/Maurits-pixe/PALACO/actions/(?:runs/[1-9][0-9]{0,18}|jobs/[1-9][0-9]{0,18}(?:/logs)?)")
MAX_JSON = 1024 * 1024
MAX_LOG = 16 * 1024 * 1024


class TransportError(Exception):
    pass


class GitHubReadOnlyTransport:
    def __init__(self, token, timeout=15):
        if (type(token) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,512}", token)
                or type(timeout) is not int or not 1 <= timeout <= 30):
            raise TransportError("invalid_transport_configuration")
        self._token = token
        self._timeout = timeout

    def _read(self, path, limit, accept):
        if type(path) is not str or not _PATH.fullmatch(path):
            raise TransportError("invalid_api_path")
        if type(limit) is not int or not 1 <= limit <= MAX_LOG:
            raise TransportError("invalid_download_limit")
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        connection = http.client.HTTPSConnection(_API_HOST, 443, timeout=self._timeout, context=context)
        try:
            connection.request("GET", path, headers={
                "Authorization": "Bearer " + self._token,
                "Accept": accept,
                "User-Agent": "PALACO-GO20-Evidence",
                "X-GitHub-Api-Version": "2022-11-28",
                "Accept-Encoding": "identity",
            })
            response = connection.getresponse()
            if response.status != 200:
                raise TransportError("unexpected_http_status")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise TransportError("unexpected_content_encoding")
            sizes = response.headers.get_all("Content-Length", [])
            if len(sizes) > 1:
                raise TransportError("ambiguous_content_length")
            size = None
            if sizes:
                if not re.fullmatch(r"[0-9]{1,20}", sizes[0]):
                    raise TransportError("invalid_content_length")
                size = int(sizes[0])
                if size > limit or response.getheader("Transfer-Encoding") is not None:
                    raise TransportError("invalid_content_length")
            data = response.read(limit + 1)
            if len(data) > limit or (size is not None and len(data) != size):
                raise TransportError("invalid_download_size")
            return data
        except TransportError:
            raise
        except Exception:
            raise TransportError("https_request_failed") from None
        finally:
            connection.close()

    def get_json(self, path):
        if type(path) is not str or path.endswith("/logs"):
            raise TransportError("invalid_metadata_path")
        try:
            return json.loads(self._read(path, MAX_JSON, "application/vnd.github+json").decode("utf-8"))
        except (ValueError, UnicodeError):
            raise TransportError("invalid_json") from None

    def get_log(self, path, limit):
        if type(path) is not str or not path.endswith("/logs"):
            raise TransportError("invalid_log_path")
        return self._read(path, limit, "application/octet-stream")
