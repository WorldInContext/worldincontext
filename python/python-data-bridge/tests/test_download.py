import hashlib
import json
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from data_bridge import (
    DownloadError,
    SourceRefused,
    SourceUnavailable,
    download,
    find_cause,
    listen,
    read_geojson,
    report,
    track,
)

CONTENT = b"some data"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


#: The types of file that the server was asked for.
accepted = []
#: The names that the clients gave.
agents = []


@pytest.fixture
def server(monkeypatch):
    """A local server that answers with the statuses of ``answers``, then with 200."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    answers, calls = [], []
    accepted.clear()
    agents.clear()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status = answers.pop(0) if answers else 200
            calls.append(status)
            accepted.append(self.headers["Accept"])
            agents.append(self.headers["User-Agent"])
            self.send_response(status)
            self.send_header("Content-Length", str(len(CONTENT)))
            if status == 429:
                self.send_header("Retry-After", "0")
            self.end_headers()
            self.wfile.write(CONTENT)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/", answers, calls
    httpd.shutdown()
    httpd.server_close()


def test_download_retries_what_may_pass(server, tmp_path):
    url, answers, calls = server
    answers += [503, 429]
    assert download(url, tmp_path / "file", sha256=DIGEST) == DIGEST
    assert (tmp_path / "file").read_bytes() == CONTENT
    assert calls == [503, 429, 200]


def test_a_server_that_says_to_come_back_at_once_is_given_some_time(server, tmp_path, monkeypatch):
    url, answers, calls = server
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    answers += [429] * 7
    assert download(url, tmp_path / "file", sha256=DIGEST) == DIGEST
    assert [wait for wait in waits if wait] == [4, 8]
    answers += [429] * 50
    with pytest.raises(DownloadError, match="Rate limit"):
        download(url, tmp_path / "file")


def test_a_type_of_file_can_be_asked_for(server, tmp_path):
    url, *_ = server
    download(url, tmp_path / "file")
    download(url, tmp_path / "file", accept="application/json")
    assert accepted == ["*/*", "application/json"]


def test_a_client_can_give_its_name(server, tmp_path):
    url, *_ = server
    download(url, tmp_path / "file")
    download(url, tmp_path / "file", user_agent="example/1.0")
    assert agents[0].startswith("python-requests/")
    assert agents[1] == "example/1.0"


def test_a_refusal_is_final(server, tmp_path):
    url, answers, calls = server
    answers += [404]
    with pytest.raises(DownloadError, match="404"):
        download(url, tmp_path / "file")
    assert calls == [404]


def test_failures_end_after_the_last_attempt(server, tmp_path):
    url, answers, calls = server
    answers += [500] * 9
    with pytest.raises(DownloadError, match="500"):
        download(url, tmp_path / "file")
    assert len(calls) == 3


@pytest.mark.parametrize("options", [{"sha256": "0" * 64}, {"max_bytes": 3}])
def test_an_unexpected_file_is_refused(server, tmp_path, options):
    with pytest.raises(DownloadError, match="expected SHA-256|larger"):
        download(server[0], tmp_path / "file", **options)


@pytest.mark.parametrize("version", ['"1"', '"2"'])
def test_a_cut_transfer_goes_on_unless_the_file_changed(monkeypatch, tmp_path, version):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setattr(sys.modules["data_bridge.download"], "_CHUNK", 1)
    ranges = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked = self.headers.get("Range")
            ranges.append(asked)
            tag = '"1"' if len(ranges) == 1 else version
            start = int(asked[6:-1]) if asked and self.headers["If-Range"] == tag else 0
            self.send_response(206 if start else 200)
            if start:
                self.send_header("Content-Range", f"bytes {start}-8/9")
            self.send_header("ETag", tag)
            self.send_header("Content-Length", str(len(CONTENT) - start))
            self.end_headers()
            self.wfile.write(CONTENT[start : start + 3])  # Always cut, until the end.

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_port}/"
        assert download(url, tmp_path / "file", attempts=2) == DIGEST
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert (tmp_path / "file").read_bytes() == CONTENT
    # The new version starts again from its first byte.
    expected = [None, "bytes=3-", "bytes=6-"]
    assert ranges == (expected if version == '"1"' else [None, "bytes=3-", "bytes=3-", "bytes=6-"])


def test_geojson_can_be_zipped(tmp_path):
    features = [{"type": "Feature", "properties": {"id": 1}, "geometry": None}]
    plain, zipped = tmp_path / "a.geojson", tmp_path / "a.zip"
    plain.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    with zipfile.ZipFile(zipped, "w") as archive:
        archive.write(plain, "a.geojson")
    assert list(read_geojson(plain)) == list(read_geojson(zipped)) == features
    with zipfile.ZipFile(zipped, "a") as archive:
        archive.write(plain, "b.geojson")
    with pytest.raises(ValueError, match="found 2"):
        list(read_geojson(zipped))


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [([403], SourceRefused), ([500] * 9, SourceUnavailable), ([404], DownloadError)],
)
def test_a_failure_says_why(server, tmp_path, statuses, expected):
    url, answers, _ = server
    answers += statuses
    with pytest.raises(DownloadError) as caught:
        download(url, tmp_path / "file")
    assert type(caught.value) is expected


def test_the_cause_is_found_behind_another_error():
    answer = requests.Response()
    answer.status_code = 403
    error = DownloadError("my own words")
    assert find_cause(error) is None
    error.__cause__ = requests.HTTPError(response=answer)
    assert find_cause(error) is SourceRefused
    error.__cause__ = requests.ConnectionError()
    assert find_cause(error) is SourceUnavailable


def test_a_web_page_is_not_a_file_of_data(server, tmp_path, monkeypatch):
    url, *_ = server
    page = b"\n<!DOCTYPE html>\n<html><head><title>En\n maintenance &amp; co</title></head></html>"
    monkeypatch.setattr(sys.modules[__name__], "CONTENT", page)
    with pytest.raises(SourceUnavailable, match="titled “En maintenance & co”"):
        download(f"{url}data.json.zip?day=1", tmp_path / "file")
    download(f"{url}page", tmp_path / "file")
    assert (tmp_path / "file").read_bytes() == page


def test_a_file_of_another_type_is_refused(server, tmp_path):
    with pytest.raises(SourceUnavailable, match=r"not a complete \.zip file"):
        download(f"{server[0]}data.zip", tmp_path / "file")
    download(f"{server[0]}data.csv", tmp_path / "file")


def test_whoever_listens_hears_how_far_it_is():
    heard = []
    report(1, 2)  # Nobody listens.
    with listen(lambda *said: heard.append(said)):
        assert list(track("ab", 2)) == ["a", "b"]
    report(1, 2)
    assert heard == [(0, 2), (1, 2), (2, 2)]
