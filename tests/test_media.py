import pytest


@pytest.fixture
def video(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "videos").mkdir()
    data = bytes(range(256)) * 40  # 10240 bytes
    (tmp_path / "videos" / "x.mp4").write_bytes(data)
    return data


def body(resp):
    return b"".join(resp.streaming_content)


def test_no_range_returns_whole_file_and_advertises_ranges(client, video):
    r = client.get("/media/videos/x.mp4")
    assert r.status_code == 200
    assert r["Accept-Ranges"] == "bytes"
    assert body(r) == video


def test_range_returns_partial_content(client, video):
    r = client.get("/media/videos/x.mp4", HTTP_RANGE="bytes=100-199")
    assert r.status_code == 206
    assert r["Content-Range"] == "bytes 100-199/10240"
    assert r["Content-Length"] == "100"
    assert r["Content-Type"] == "video/mp4"
    assert body(r) == video[100:200]


def test_open_ended_and_suffix_ranges(client, video):
    r = client.get("/media/videos/x.mp4", HTTP_RANGE="bytes=10000-")
    assert r.status_code == 206 and body(r) == video[10000:]
    r = client.get("/media/videos/x.mp4", HTTP_RANGE="bytes=-40")
    assert r["Content-Range"] == "bytes 10200-10239/10240" and body(r) == video[-40:]


def test_range_past_end_is_416(client, video):
    r = client.get("/media/videos/x.mp4", HTTP_RANGE="bytes=20000-")
    assert r.status_code == 416
    assert r["Content-Range"] == "bytes */10240"


def test_path_traversal_and_missing_are_404(client, video):
    assert (
        client.get("/media/../settings.py", HTTP_RANGE="bytes=0-10").status_code == 404
    )
    assert (
        client.get("/media/videos/nope.mp4", HTTP_RANGE="bytes=0-10").status_code == 404
    )
