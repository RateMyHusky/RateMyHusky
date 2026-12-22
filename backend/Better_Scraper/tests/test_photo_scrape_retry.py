import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_scrape as ps

HTML = '<ul><li><h3>Jane Doe</h3><a href="/people/jane-doe/">Jane Doe</a></li></ul>'


class _Resp:
    def __init__(self, status_code, url, text=""):
        self.status_code, self.url, self.text = status_code, url, text


class _Session:
    def __init__(self, statuses):
        self.statuses, self.calls = list(statuses), 0

    def get(self, url, timeout=None, allow_redirects=True):
        self.calls += 1
        s = self.statuses.pop(0)
        if isinstance(s, Exception):
            raise s
        return _Resp(s, url, HTML if s == 200 else "")


def test_page_that_429s_once_is_retried_and_scraped(monkeypatch):
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)
    session = _Session([429, 200])
    people, _ = ps.scrape_directory_page(session, "https://camd.northeastern.edu/people/")
    assert session.calls == 2
    assert [p["name"] for p in people] == ["Jane Doe"]


def test_timeout_is_retried(monkeypatch):
    import requests
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)
    session = _Session([requests.Timeout(), 200])
    people, _ = ps.scrape_directory_page(session, "https://camd.northeastern.edu/people/")
    assert len(people) == 1


def test_page_that_keeps_failing_prints_one_line(monkeypatch, capsys):
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)
    session = _Session([503, 503, 503, 503])
    assert ps.scrape_directory_page(session, "https://camd.northeastern.edu/people/") == ([], None)
    assert session.calls == 4
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and "camd" in out[0] and "https://camd.northeastern.edu/people/" in out[0]
