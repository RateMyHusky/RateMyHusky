import io, os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import compute_focus as cf
from compute_focus import Face


def test_no_faces_returns_default_no_face_bucket():
    fx, fy, bucket, n = cf.select_focus([], 800, 600)
    assert (fx, fy) == cf.DEFAULT_FOCUS
    assert bucket == "no_face"
    assert n == 0


def test_single_centered_face_is_confident_and_centered_x():
    # 800x1000 portrait, face 200x200 centered horizontally near top third
    face = Face(x=300, y=200, w=200, h=200)  # center at (400, 300)
    fx, fy, bucket, n = cf.select_focus([face], 800, 1000)
    assert bucket == "confident"
    assert n == 1
    assert abs(fx - 50.0) < 0.01          # 400/800 = 50%
    # face center y = 300/1000 = 30%, minus headroom (10% of height) = 20%
    assert abs(fy - 20.0) < 0.01


def test_focus_y_clamped_to_zero_when_face_at_very_top():
    face = Face(x=300, y=0, w=200, h=50)   # center y = 25, headroom pushes negative
    fx, fy, bucket, n = cf.select_focus([face], 800, 1000)
    assert fy == 0.0


def test_prof_with_baby_picks_larger_face():
    prof = Face(x=300, y=200, w=300, h=300)   # big, center (450, 350)
    baby = Face(x=120, y=420, w=90, h=90)     # small
    fx, fy, bucket, n = cf.select_focus([prof, baby], 900, 900)
    assert bucket == "confident"
    assert n == 2
    assert abs(fx - (450 / 900 * 100)) < 0.01


def test_two_comparable_adults_is_ambiguous():
    left = Face(x=100, y=300, w=220, h=220)   # center (210, 410)
    right = Face(x=560, y=300, w=220, h=220)  # center (670, 410), mirror -> same score
    fx, fy, bucket, n = cf.select_focus([left, right], 880, 880)
    assert bucket == "ambiguous"
    assert (fx, fy) == cf.DEFAULT_FOCUS
    assert n == 2


def test_centrality_breaks_tie_toward_center_face_when_size_equal():
    centered = Face(x=340, y=340, w=200, h=200)  # center (440, 440) ~ image center
    cornered = Face(x=0, y=0, w=200, h=200)      # center (100, 100)
    s_c = cf.score_face(centered, 880, 880)
    s_k = cf.score_face(cornered, 880, 880)
    assert s_c > s_k


class _Raw(io.BytesIO):
    def read1(self, n, decode_content=None):
        return super().read1(n)


class _Resp:
    def __init__(self, status, content=b""):
        self.status_code = status
        self.raw = _Raw(content)

    def close(self):
        pass


class _FakeSession:
    def __init__(self, ok_urls):
        self.ok_urls, self.calls = ok_urls, []

    def get(self, url, timeout=None, stream=False):
        import cv2
        import numpy as np
        self.calls.append(url)
        if url not in self.ok_urls:
            return _Resp(404)
        ok, buf = cv2.imencode(".png", np.zeros((10, 10, 3), dtype=np.uint8))
        return _Resp(200, buf.tobytes())


def test_process_row_falls_back_to_stored_url_when_upgraded_url_fails(monkeypatch):
    monkeypatch.setattr(cf, "detect_faces", lambda img: [Face(x=3, y=1, w=4, h=4)])
    stored = "https://x.edu/uploads/jane-400x400.jpg"
    session = _FakeSession({stored})
    row = cf.process_row({"image_url": stored}, session)
    assert session.calls == ["https://x.edu/uploads/jane.jpg", stored]
    assert row["_bucket"] == "confident"


def test_process_row_uses_upgraded_url_first_when_it_works(monkeypatch):
    monkeypatch.setattr(cf, "detect_faces", lambda img: [Face(x=3, y=1, w=4, h=4)])
    stored = "https://x.edu/uploads/jane-400x400.jpg"
    session = _FakeSession({"https://x.edu/uploads/jane.jpg", stored})
    cf.process_row({"image_url": stored}, session)
    assert session.calls == ["https://x.edu/uploads/jane.jpg"]


class _SeqSession:
    """Returns/raises the queued outcomes in order, one per get()."""
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def get(self, url, timeout=None, stream=False):
        self.calls += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def _jpeg_bytes():
    import numpy as np, cv2
    ok, buf = cv2.imencode(".jpg", np.zeros((8, 8, 3), dtype=np.uint8))
    return buf.tobytes()


def _patch_sleep(monkeypatch):
    sleeps = []
    monkeypatch.setattr(cf, "_sleep", sleeps.append)
    return sleeps


def test_fetch_retries_429_then_succeeds(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    session = _SeqSession([_Resp(429), _Resp(200, _jpeg_bytes())])
    assert cf.fetch_image("https://x.edu/a.jpg", session) is not None
    assert sleeps == [5]


def test_fetch_gives_up_after_four_503s(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    session = _SeqSession([_Resp(503)] * 4)
    assert cf.fetch_image("https://x.edu/a.jpg", session) is None
    assert sleeps == [5, 10, 15]
    assert session.calls == 4


def test_fetch_404_returns_none_without_retry(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    session = _SeqSession([_Resp(404)])
    assert cf.fetch_image("https://x.edu/a.jpg", session) is None
    assert session.calls == 1
    assert sleeps == []


def test_fetch_retries_after_exception(monkeypatch):
    sleeps = _patch_sleep(monkeypatch)
    session = _SeqSession([TimeoutError("slow"), _Resp(200, _jpeg_bytes())])
    assert cf.fetch_image("https://x.edu/a.jpg", session) is not None
    assert sleeps == [5]


def test_failed_download_is_not_no_face_and_is_tried_once(monkeypatch):
    session = _SeqSession([_Resp(404)])
    row = cf.process_row({"image_url": "https://x.edu/uploads/jane.jpg"}, session)
    assert row["_bucket"] == "fetch_failed"


def test_fetch_stops_at_the_size_cap(monkeypatch):
    monkeypatch.setattr(cf, "MAX_BYTES", 1000)
    resp = _Resp(200, b"x" * 500_000)
    session = _SeqSession([resp])
    assert cf.fetch_image("https://x.edu/a.jpg", session) is None
    assert resp.raw.tell() < 500_000
    assert session.calls == 1


def test_fetch_gives_up_on_a_trickling_body_without_retry(monkeypatch):
    def slow(resp, cap):
        raise TimeoutError("body")
    monkeypatch.setattr(cf, "read_capped", slow)
    session = _SeqSession([_Resp(200, b"x")])
    assert cf.fetch_image("https://x.edu/a.jpg", session) is None
    assert session.calls == 1
