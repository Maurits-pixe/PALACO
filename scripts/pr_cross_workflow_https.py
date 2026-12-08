"""Read-only, bounded HTTPS transport for the GO-20 evidence adapter.

Log redirects are opt-in, single-hop, and use an externally configured exact
host allowlist. API credentials are never forwarded to download hosts.
No trust or authorization decision is made by this transport.
"""
import json
import re
import ssl
import http.client
from urllib.parse import urlsplit

_API_HOST = "api.github.com"
_PATH = re.compile(r"/repos/Maurits-pixe/PALACO/actions/(?:runs/[1-9][0-9]{0,18}|jobs/[1-9][0-9]{0,18}(?:/logs)?)")
MAX_JSON = 1024 * 1024
MAX_LOG = 16 * 1024 * 1024


class TransportError(Exception):
    pass


class GitHubReadOnlyTransport:
    def __init__(self, token, timeout=15, download_hosts=()):
        if (type(token) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,512}", token)
                or type(timeout) is not int or not 1 <= timeout <= 30):
            raise TransportError("invalid_transport_configuration")
        if (type(download_hosts) is not tuple or len(download_hosts) > 8
                or any(type(h) is not str or len(h) > 253
                       or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", h)
                       or h == _API_HOST
                       or not (h.endswith(".actions.githubusercontent.com")
                               or h.endswith(".blob.core.windows.net"))
                       for h in download_hosts)):
            raise TransportError("invalid_download_hosts")
        self._download_hosts = frozenset(download_hosts)
        self._token = token
        self._timeout = timeout

    def _read(self, path, limit, accept):
        if type(path) is not str or not _PATH.fullmatch(path):
            raise TransportError("invalid_api_path")
        if type(limit) is not int or not 1 <= limit <= MAX_LOG:
            raise TransportError("invalid_download_limit")
        result = self._request(_API_HOST, path, limit, accept, authenticated=True,
                               allow_redirect=path.endswith("/logs") and bool(self._download_hosts))
        if type(result) is bytes:
            return result
        host, target = result
        return self._request(host, target, limit, accept, authenticated=False,
                             allow_redirect=False)

    def _redirect(self, response):
        locations = response.headers.get_all("Location", [])
        if len(locations) != 1:
            raise TransportError("invalid_redirect")
        location = locations[0]
        if (type(location) is not str or not 1 <= len(location) <= 8192
                or any(ord(ch) < 33 or ord(ch) > 126 for ch in location)
                or "\\" in location or "#" in location):
            raise TransportError("invalid_redirect")
        try:
            url = urlsplit(location)
            if (url.scheme != "https" or url.netloc not in self._download_hosts
                    or url.hostname != url.netloc or not url.path.startswith("/")
                    or url.path.startswith("//") or not url.query):
                raise TransportError("unapproved_redirect")
            return url.hostname, url.path + "?" + url.query
        except ValueError:
            raise TransportError("invalid_redirect") from None

    def _request(self, host, path, limit, accept, *, authenticated, allow_redirect):
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        connection = http.client.HTTPSConnection(host, 443, timeout=self._timeout, context=context)
        try:
            headers = {
                "Accept": accept,
                "User-Agent": "PALACO-GO20-Evidence",
                "Accept-Encoding": "identity",
            }
            if authenticated:
                headers["Authorization"] = "Bearer " + self._token
                headers["X-GitHub-Api-Version"] = "2022-11-28"
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            if response.status == 302 and allow_redirect:
                return self._redirect(response)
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
