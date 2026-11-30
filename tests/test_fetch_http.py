import httpx
import pytest

from pipeline.fetch import http


def client_for(handler):
    return http.make_client(httpx.MockTransport(handler))


def test_download_retries_then_writes(tmp_path):
    responses = iter([httpx.Response(503), httpx.Response(200, content=b"abc")])
    with client_for(lambda r: next(responses)) as client:
        path = http.download(client, "https://example.test/f", tmp_path / "f.bin", backoff_s=0)
    assert path.read_bytes() == b"abc"


def test_download_client_error_leaves_nothing(tmp_path):
    with client_for(lambda r: httpx.Response(404)) as client, pytest.raises(httpx.HTTPStatusError):
        http.download(client, "https://example.test/f", tmp_path / "f.bin", backoff_s=0)
    assert not list(tmp_path.iterdir())
