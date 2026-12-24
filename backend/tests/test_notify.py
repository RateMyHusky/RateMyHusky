import notify


class _Resp:
    def __init__(self, status=200):
        self.status_code = status
        self.ok = 200 <= status < 300


def _capture_post(monkeypatch):
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent["url"] = url
        sent["payload"] = json
        return _Resp(200)

    monkeypatch.setattr(notify.http_requests, "post", fake_post)
    return sent


def test_send_defaults_to_the_team_inbox_with_text_only(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    sent = _capture_post(monkeypatch)
    assert notify.send_team_email("s", "t") is True
    assert sent["payload"]["to"] == ["feedback@ratemyhusky.com"]
    assert "html" not in sent["payload"]
    assert sent["payload"]["from"] == "RateMyHusky <feedback@ratemyhusky.com>"


def test_send_to_another_inbox_with_html(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    sent = _capture_post(monkeypatch)
    assert notify.send_team_email("s", "t", to=notify.DIGEST_EMAIL, html="<p>x</p>") is True
    assert sent["payload"]["to"] == ["ratings@ratemyhusky.com"]
    assert sent["payload"]["html"] == "<p>x</p>"
    assert sent["payload"]["text"] == "t"
    assert sent["payload"]["from"] == "RateMyHusky <feedback@ratemyhusky.com>"


def _fail_post(monkeypatch, exc):
    def fake_post(*a, **k):
        raise exc
    monkeypatch.setattr(notify.http_requests, "post", fake_post)


def test_status_says_whether_the_email_may_still_have_gone_out(monkeypatch):
    ex = notify.http_requests.exceptions
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    assert notify.send_team_email_status("s", "t") == notify.NOT_SENT   # no key
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    _capture_post(monkeypatch)
    assert notify.send_team_email_status("s", "t") == notify.SENT
    monkeypatch.setattr(notify.http_requests, "post", lambda *a, **k: _Resp(500))
    assert notify.send_team_email_status("s", "t") == notify.NOT_SENT   # Resend said no
    for exc, want in ((ex.ConnectionError(), notify.NOT_SENT), (ex.ConnectTimeout(), notify.NOT_SENT),
                      (ex.ReadTimeout(), notify.UNKNOWN), (RuntimeError("boom"), notify.UNKNOWN)):
        _fail_post(monkeypatch, exc)
        assert notify.send_team_email_status("s", "t") == want, exc
        assert notify.send_team_email("s", "t") is False
