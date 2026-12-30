import io
import re
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from data_bridge import DownloadError, RemoteFile


class Site:
    """An archive of two documents, on a local server."""

    def __init__(self):
        file = io.BytesIO()
        with zipfile.ZipFile(file, "w") as archive:
            archive.writestr("large", b"0" * 50_000)
            archive.writestr("small", b"found")
        self.content, self.version, self.sent = file.getvalue(), '"1"', 0
        self.answers, self.by_parts, self.asked = [], True, []


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    site = Site()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, body = site.answers.pop(0) if site.answers else 206, site.content
            first, last = map(int, re.findall(r"\d+", self.headers["Range"]))
            site.asked.append((first, last))
            same = self.headers.get("If-Range", site.version) == site.version
            if status == 206 and not (site.by_parts and same):
                status = 200
            self.send_response(status)
            if status == 206:
                body = body[first : last + 1]
                end = first + len(body) - 1
                self.send_header("Content-Range", f"bytes {first}-{end}/{len(site.content)}")
            self.send_header("ETag", site.version)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            site.sent += len(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    site.url = f"http://127.0.0.1:{httpd.server_port}/"
    yield site
    httpd.shutdown()
    httpd.server_close()


def test_only_what_is_read_is_downloaded(site):
    with zipfile.ZipFile(RemoteFile(site.url, block=1000)) as archive:
        assert archive.read("small") == b"found"
        assert site.sent < 5000
        assert archive.read("large") == b"0" * 50_000


def test_failures_that_may_pass_are_retried(site):
    site.answers += [503, 206, 500]
    file = io.BufferedReader(RemoteFile(site.url, block=30_000))
    assert file.read() == site.content


def test_two_versions_never_mix(site):
    file = RemoteFile(site.url, block=1000)
    site.version = '"2"'
    file.seek(5000)
    with pytest.raises(DownloadError, match="changed"):
        file.read(1)


def test_a_server_that_only_sends_whole_files(site):
    site.by_parts = False
    with pytest.raises(DownloadError, match="by parts"):
        RemoteFile(site.url)


def test_a_refusal_is_final(site):
    site.answers += [404]
    with pytest.raises(DownloadError, match="404"):
        RemoteFile(site.url)


def test_a_read_can_be_one_request_for_exactly_what_is_asked(site):
    file = RemoteFile(site.url, block=None)
    file.seek(100)
    assert file.read(200) == site.content[100:300]
    assert site.asked[1:] == [(100, 299)]
    assert file.read() == site.content[300:]
    assert file.read(1) == file.read(0) == b""
    file.seek(0)
    assert file.read(0) == b""
    site.version = '"2"'
    file.seek(0)
    with pytest.raises(DownloadError, match="changed"):
        file.read(1)
