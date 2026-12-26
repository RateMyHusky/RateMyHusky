import io, os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import pytest
import fold_photo_results as fr

IT = {"name": "Jane Doe", "slug": "jane-doe", "mode": "old", "current_url": "https://x.edu/wp-content/uploads/2018/02/d.jpg", "current_year": 2018}
def res(url, date="", **kw): return {"name": "Jane Doe", "image_url": url, "photo_date": date, **kw}


def test_accept_result_old_mode_needs_newer():
    assert fr.accept_result(IT, res("https://y.edu/a/2017.jpg", "2017")) == (False, "not_newer")
    assert fr.accept_result(IT, res("https://y.edu/a/b.jpg", "")) == (False, "not_newer")
    assert fr.accept_result(IT, res("https://y.edu/2022/05/b.jpg", "2022", date_evidence="url")) == (True, "ok")
    assert fr.accept_result(IT, res("https://x.edu/wp-content/uploads/2018/02/d-300x300.jpg", "2024"))[1] == "same_as_current"
    assert fr.accept_result(IT, res("https://y.edu/a/b.jpg", "2024", date_evidence="unknown")) == (False, "not_newer")
    assert fr.accept_result(IT, res("https://y.edu/a/b.jpg", "2024", date_evidence="page")) == (True, "ok")


def test_accept_result_undated_current_needs_2023():
    it = dict(IT, current_year="", current_url="https://coe.northeastern.edu/profiles/k.jpg")
    assert fr.accept_result(it, res("https://y.edu/b.jpg", "2022")) == (False, "not_newer")
    assert fr.accept_result(it, res("https://y.edu/2023/05/b.jpg", "2023", date_evidence="url")) == (True, "ok")


def test_accept_result_missing_mode_any_date():
    it = dict(IT, mode="missing", current_url="", current_year="")
    assert fr.accept_result(it, res("https://y.edu/b.jpg", "")) == (True, "ok")
    assert fr.accept_result(it, res("")) == (False, "empty")
    assert fr.accept_result(it, res("https://y.edu/logo.png")) == (False, "implausible")


def test_fold_batch_rejects_misaligned():
    items = [dict(IT, name="A A", slug="a"), dict(IT, name="B B", slug="b")]
    with pytest.raises(ValueError):
        fr.fold_batch("cssh_000", items, [{"name": "A A"}])
    with pytest.raises(ValueError):
        fr.fold_batch("cssh_000", items, [{"name": "B B"}, {"name": "A A"}])


def test_fold_batch_builds_rows():
    items = [dict(IT, name="A A", slug="a"), dict(IT, name="B B", slug="b")]
    results = [{"name": "A A", "image_url": "https://y.edu/a/b.jpg", "photo_date": "Spring 2024",
                "date_evidence": "page", "confidence": "high", "source_tier": "dept", "source_page": "https://y.edu/a"},
               {"name": "B B", "image_url": ""}]
    rows = fr.fold_batch("cssh_000", items, results)
    assert len(rows) == 1
    r = rows[0]
    assert (r["slug"], r["stage"], r["reason"], r["new_year"], r["old_year"]) == ("a", "agent", "old", 2024, 2018)
    assert (r["photo_date"], r["date_evidence"], r["confidence"], r["source_tier"]) == ("Spring 2024", "page", "high", "dept")


def test_shared_hash_rejects_across_people():
    new = [{"slug": "a", "md5": "m1", "ahash": "h1"}, {"slug": "b", "md5": "m2", "ahash": "h1"},
           {"slug": "c", "md5": "m3", "ahash": "h3"}, {"slug": "d", "md5": "m4", "ahash": "h4"}]
    cur = [{"slug": "z", "md5": "m3", "ahash": "hz"}, {"slug": "d", "md5": "m4", "ahash": "h4"}]
    assert fr.shared_hash_rejects(new, cur) == {0: "shared_image", 1: "shared_image",
                                                2: "shared_image", 3: "same_as_current"}


def test_shared_hash_rejects_ignores_empty_ahash():
    new = [{"slug": "a", "md5": "", "ahash": ""}, {"slug": "b", "md5": "", "ahash": ""}]
    assert fr.shared_hash_rejects(new, []) == {}


def test_image_facts_small_png():
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (200, 240), "white").save(b, "PNG")
    f = fr.image_facts(b.getvalue())
    assert (f["w"], f["h"]) == (200, 240) and len(f["ahash"]) == 256


def test_image_facts_unreadable():
    f = fr.image_facts(b"not an image")
    assert (f["w"], f["h"], f["ahash"]) == (0, 0, "")


def test_flags_for():
    ok = {"status": 200, "content_type": "image/jpeg", "size": 50000, "w": 400, "h": 500, "last_modified": ""}
    assert fr.flags_for(ok, None) == []
    small = dict(ok, size=5000, w=100, h=300)
    assert fr.flags_for(small, None) == ["small_file", "small_dims", "odd_aspect"]
    old = dict(ok, last_modified="Mon, 01 Jan 2018 00:00:00 GMT")
    cur = dict(ok, last_modified="Mon, 01 Jan 2020 00:00:00 GMT")
    assert fr.flags_for(old, cur) == ["older_than_current"]


def test_fold_cmd_marks_state_and_skips_bad(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    (tmp_path / "batches").mkdir()
    items = [dict(IT, name="A A", slug="a")]
    (tmp_path / "batches" / "g_000.json").write_text(json.dumps(items))
    (tmp_path / "batches" / "g_000.result.json").write_text(json.dumps(
        [{"name": "A A", "image_url": "https://y.edu/2024/05/b.jpg", "photo_date": "2024", "date_evidence": "url"}]))
    (tmp_path / "batches" / "g_001.json").write_text(json.dumps(items))
    (tmp_path / "batches" / "g_001.result.json").write_text(json.dumps([]))
    (tmp_path / "queue_state.json").write_text(json.dumps({"g_000": "pending", "g_001": "pending"}))
    fr.cmd_fold()
    assert json.loads((tmp_path / "queue_state.json").read_text()) == {"g_000": "done", "g_001": "bad"}
    assert [r["slug"] for r in fr.read_csv(str(tmp_path / "changes.csv"))] == ["a"]
    fr.cmd_fold()  # done batches are not folded again
    assert len(fr.read_csv(str(tmp_path / "changes.csv"))) == 1


def _resolver(*ips):
    return lambda host, port: [(2, 1, 6, "", (ip, 0)) for ip in ips]


def test_is_safe_fetch_url():
    pub = _resolver("93.184.216.34")
    assert fr.is_safe_fetch_url("https://y.edu/a.jpg", pub)
    for bad in ("http://127.0.0.1/a.jpg", "http://10.0.0.5/a.jpg", "file:///etc/x.jpg",
                "http://169.254.169.254/a.jpg", "http://100.64.0.1/a.jpg", "http://[::ffff:10.0.0.1]/a.jpg", "ftp://y.edu/a.jpg", "http:///a.jpg"):
        assert not fr.is_safe_fetch_url(bad, _resolver(bad.split("//")[1].split("/")[0] or "0.0.0.0"))
    assert not fr.is_safe_fetch_url("https://evil.test/a.jpg", _resolver("93.184.216.34", "10.1.1.1"))
    assert not fr.is_safe_fetch_url("https://nohost.test/a.jpg", lambda h, p: (_ for _ in ()).throw(OSError()))


def test_check_rejects_unsafe_and_oversize(tmp_path, monkeypatch):
    import photo_refresh as rf
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    rf_fields = rf.CHANGES_FIELDS
    fr.write_csv(str(tmp_path / "inventory.csv"), [], ["slug", "image_url"])
    fr.write_csv(str(tmp_path / "changes.csv"),
                 [{"slug": "a", "new_url": "http://127.0.0.1/a.jpg", "stage": "agent"}], rf_fields)
    fr.cmd_check()
    row = fr.read_csv(str(tmp_path / "proposed.csv"))[0]
    assert (row["http_status"], row["auto_reject"]) == ("", "unsafe_url")


def test_read_capped():
    assert fr.read_capped(_Resp(200, body=b"x" * 1200), 2000) == (b"x" * 1200, False)
    assert fr.read_capped(_Resp(200, body=b"x" * 1200), 1000)[1] is True


def test_read_capped_gives_up_on_a_trickling_server(monkeypatch):
    clock = iter(range(0, 1000, 20))
    monkeypatch.setattr(fr.time, "monotonic", lambda: next(clock))
    r = _Resp(200)
    r.raw.read1 = lambda n, decode_content: b"x"
    with pytest.raises(TimeoutError):
        fr.read_capped(r, 2000)


class _Raw:
    def __init__(self, body): self._body = io.BytesIO(body)
    def read1(self, n, decode_content): return self._body.read(n)


class _Resp:
    def __init__(self, status, headers=None, body=b""):
        self.status_code, self.headers, self.raw = status, headers or {}, _Raw(body)
    def close(self): pass


class _Session:
    def __init__(self, routes): self.routes, self.calls = routes, []
    def get(self, url, timeout=30, **kw):
        assert kw.get("allow_redirects") is False
        self.calls.append(url)
        return self.routes[url]


def _png():
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (200, 240), "white").save(b, "PNG")
    return b.getvalue()


def _host_resolver(host, port):
    ip = {"internal.test": "127.0.0.1"}.get(host, "93.184.216.34")
    return [(2, 1, 6, "", (ip, 0))]


def test_redirect_to_public_host_is_followed():
    s = _Session({"https://a.edu/x.jpg": _Resp(301, {"Location": "/y.jpg"}),
                  "https://a.edu/y.jpg": _Resp(200, {"Content-Type": "image/png"}, _png())})
    f = fr.fetch_facts_one(s, "https://a.edu/x.jpg", _host_resolver)
    assert f["status"] == 200 and f["w"] == 200


def test_redirect_to_loopback_is_unsafe():
    s = _Session({"https://a.edu/x.jpg": _Resp(302, {"Location": "http://internal.test/p.jpg"})})
    assert fr.fetch_facts_one(s, "https://a.edu/x.jpg", _host_resolver) == {"status": None, "unsafe": True}
    assert s.calls == ["https://a.edu/x.jpg"]


def test_too_many_redirects_is_http_error():
    routes = {f"https://a.edu/{i}.jpg": _Resp(301, {"Location": f"/{i + 1}.jpg"}) for i in range(6)}
    f = fr.fetch_facts_one(_Session(routes), "https://a.edu/0.jpg", _host_resolver)
    assert f["status"] == 310


def test_fold_cmd_malformed_results_mark_bad_only(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    (tmp_path / "batches").mkdir()
    items = [dict(IT, name="A A", slug="a")]
    bad = {"g_000": ["not a dict"], "g_001": [{"name": None}], "g_002": [{"image_url": "x"}]}
    for bid, r in bad.items():
        (tmp_path / "batches" / f"{bid}.json").write_text(json.dumps(items))
        (tmp_path / "batches" / f"{bid}.result.json").write_text(json.dumps(r))
    (tmp_path / "batches" / "g_003.json").write_text(json.dumps(items))
    (tmp_path / "batches" / "g_003.result.json").write_text(json.dumps(
        [{"name": "A A", "image_url": "https://y.edu/2024/05/b.jpg", "photo_date": "2024", "date_evidence": "url"}]))
    fr.cmd_fold()
    state = json.loads((tmp_path / "queue_state.json").read_text())
    assert state == {"g_000": "bad", "g_001": "bad", "g_002": "bad", "g_003": "done"}


def _two_rejects(tmp_path):
    import json
    (tmp_path / "rejects.json").write_text(json.dumps({"a": ["https://y.edu/a/one.jpg", "https://y.edu/a/two.jpg"]}))


def test_fold_keeps_both_rejected_urls_filtered(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    _two_rejects(tmp_path)
    (tmp_path / "batches").mkdir()
    items = [dict(IT, name="A A", slug="a")]
    for n, u in (("g_000", "one"), ("g_001", "two")):
        (tmp_path / "batches" / (n + ".json")).write_text(json.dumps(items))
        (tmp_path / "batches" / (n + ".result.json")).write_text(json.dumps(
            [{"name": "A A", "image_url": f"https://y.edu/a/{u}.jpg", "photo_date": "2024", "date_evidence": "url"}]))
    fr.cmd_fold()
    assert fr.read_csv(str(tmp_path / "changes.csv")) == []


def test_check_keeps_both_rejected_urls_filtered(tmp_path, monkeypatch):
    import photo_refresh as rf
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    _two_rejects(tmp_path)
    fr.write_csv(str(tmp_path / "inventory.csv"), [], ["slug", "image_url"])
    fr.write_csv(str(tmp_path / "changes.csv"),
                 [{"slug": "a", "new_url": "https://y.edu/a/one.jpg", "stage": "agent"},
                  {"slug": "a", "new_url": "https://y.edu/a/two.jpg", "stage": "agent"}], rf.CHANGES_FIELDS)
    fr.cmd_check()
    assert fr.read_csv(str(tmp_path / "proposed.csv")) == []


def test_shared_hash_rejects_judges_rows_of_one_slug_separately():
    new = [{"slug": "x", "md5": "mp", "ahash": "hp"}, {"slug": "x", "md5": "mg", "ahash": "hg"},
           {"slug": "y", "md5": "mp", "ahash": "hp"}]
    assert fr.shared_hash_rejects(new, []) == {0: "shared_image", 2: "shared_image"}
    same = [{"slug": "x", "md5": "m", "ahash": "h"}, {"slug": "x", "md5": "m", "ahash": "h"}]
    assert fr.shared_hash_rejects(same, []) == {}


def test_check_rejects_only_the_placeholder_row_of_a_slug(tmp_path, monkeypatch):
    import photo_refresh as rf
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    fr.write_csv(str(tmp_path / "inventory.csv"), [], ["slug", "image_url"])
    ph, good, other = "https://y.edu/ph.jpg", "https://y.edu/good.jpg", "https://y.edu/ph2.jpg"
    fr.write_csv(str(tmp_path / "changes.csv"),
                 [{"slug": "x", "new_url": ph, "stage": "directory"},
                  {"slug": "x", "new_url": good, "stage": "agent"},
                  {"slug": "y", "new_url": other, "stage": "agent"}], rf.CHANGES_FIELDS)
    f = lambda md5, ah: {"status": 200, "content_type": "image/jpeg", "last_modified": "",
                         "md5": md5, "ahash": ah, "w": 300, "h": 300, "size": 20000}
    import json
    (tmp_path / "hash_cache.json").write_text(json.dumps(
        {ph: f("mp", "hp"), good: f("mg", "hg"), other: f("mp", "hp")}))
    fr.cmd_check()
    got = {(r["slug"], r["new_url"]): r["auto_reject"] for r in fr.read_csv(str(tmp_path / "proposed.csv"))}
    assert got == {("x", ph): "shared_image", ("x", good): "", ("y", other): "shared_image"}


def test_fold_stores_full_size_url():
    items = [dict(IT, name="A A", slug="a")]
    results = [{"name": "A A", "image_url": "https://y.edu/wp-content/uploads/2024/08/a-300x300.jpg",
                "photo_date": "2024", "date_evidence": "page"}]
    assert fr.fold_batch("g_000", items, results)[0]["new_url"] == "https://y.edu/wp-content/uploads/2024/08/a.jpg"


def test_url_date_evidence_must_match_the_url():
    assert fr.accept_result(IT, res("https://y.edu/a/b.jpg", "2024", date_evidence="url")) == (False, "not_newer")
    assert fr.accept_result(IT, res("https://y.edu/2017/05/b.jpg", "2024", date_evidence="url")) == (False, "not_newer")
    assert fr.accept_result(IT, res("https://y.edu/2024/05/b.jpg", "2024", date_evidence="url")) == (True, "ok")
    assert fr.accept_result(IT, res("https://y.edu/a/b.jpg", "2024", date_evidence="page")) == (True, "ok")


def test_fold_records_thumbnail_as_fallback():
    items = [dict(IT, name="A A", slug="a"), dict(IT, name="B B", slug="b")]
    thumb = "https://y.edu/wp-content/uploads/2024/08/a-300x300.jpg"
    results = [{"name": "A A", "image_url": thumb, "photo_date": "2024", "date_evidence": "page"},
               {"name": "B B", "image_url": "https://y.edu/wp-content/uploads/2024/08/b.jpg",
                "photo_date": "2024", "date_evidence": "page"}]
    rows = fr.fold_batch("g_000", items, results)
    assert (rows[0]["fallback_url"], rows[1]["fallback_url"]) == (thumb, "")


def _fallback_check(tmp_path, monkeypatch, cache, fallback="https://y.edu/a-300x300.jpg", inventory=()):
    import json
    import photo_refresh as rf
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    fr.write_csv(str(tmp_path / "inventory.csv"), list(inventory), ["slug", "image_url"])
    fr.write_csv(str(tmp_path / "changes.csv"),
                 [{"slug": "a", "new_url": "https://y.edu/a.jpg", "fallback_url": fallback, "stage": "agent"}],
                 rf.CHANGES_FIELDS)
    (tmp_path / "hash_cache.json").write_text(json.dumps(cache))
    fr.cmd_check()
    return fr.read_csv(str(tmp_path / "proposed.csv"))[0]


_OK = {"status": 200, "content_type": "image/jpeg", "last_modified": "", "md5": "m", "ahash": "h",
       "w": 300, "h": 300, "size": 20000}
_404 = dict(_OK, status=404, content_type="text/html", md5="", ahash="", w=0, h=0, size=0)


def test_check_falls_back_to_thumbnail_on_404(tmp_path, monkeypatch):
    row = _fallback_check(tmp_path, monkeypatch,
                          {"https://y.edu/a.jpg": _404, "https://y.edu/a-300x300.jpg": _OK})
    assert row["new_url"] == "https://y.edu/a-300x300.jpg"
    assert row["auto_reject"] == "" and "thumbnail" in row["flags"].split(";")


def test_check_keeps_http_error_when_fallback_also_fails(tmp_path, monkeypatch):
    row = _fallback_check(tmp_path, monkeypatch,
                          {"https://y.edu/a.jpg": _404, "https://y.edu/a-300x300.jpg": _404})
    assert row["new_url"] == "https://y.edu/a.jpg"
    assert row["auto_reject"] == "http_error"


def test_check_never_fetches_unsafe_fallback(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(fr, "get_with_backoff", lambda s, url, **kw: calls.append(url) or (_ for _ in ()).throw(OSError()))
    row = _fallback_check(tmp_path, monkeypatch, {"https://y.edu/a.jpg": _404},
                          fallback="http://127.0.0.1/a-300x300.jpg")
    assert row["auto_reject"] == "http_error" and row["new_url"] == "https://y.edu/a.jpg"
    assert calls == []


def test_check_rejects_fallback_thumbnail_that_matches_another_professors_photo(tmp_path, monkeypatch):
    row = _fallback_check(tmp_path, monkeypatch,
                          {"https://y.edu/a.jpg": _404, "https://y.edu/a-300x300.jpg": _OK,
                           "https://y.edu/b.jpg": _OK},
                          inventory=[{"slug": "b", "image_url": "https://y.edu/b.jpg"}])
    assert row["auto_reject"] == "shared_image"
    assert "thumbnail" not in row["flags"].split(";")


def test_check_keeps_http_error_when_fallback_is_not_an_image(tmp_path, monkeypatch):
    row = _fallback_check(tmp_path, monkeypatch,
                          {"https://y.edu/a.jpg": _404,
                           "https://y.edu/a-300x300.jpg": dict(_OK, content_type="text/html")})
    assert row["new_url"] == "https://y.edu/a.jpg"
    assert row["auto_reject"] == "http_error"


def test_page_date_cannot_beat_an_older_upload_folder():
    assert fr.accept_result(IT, res("https://y.edu/2012/01/b.jpg", "2024", date_evidence="page")) == (False, "not_newer")


def test_flags_handles_last_modified_without_a_zone():
    ok = {"size": 50000, "w": 400, "h": 500}
    assert fr.flags_for(dict(ok, last_modified="Mon, 01 Jan 2018 00:00:00"),
                        dict(ok, last_modified="Mon, 01 Jan 2020 00:00:00 GMT")) == ["older_than_current"]


def test_flags_a_photo_smaller_than_the_current_one():
    new = {"size": 50000, "w": 300, "h": 175}
    assert fr.flags_for(new, {"w": 1375, "h": 1833}) == ["smaller_than_current"]
    assert fr.flags_for(new, {"w": 150, "h": 150}) == []
    assert fr.flags_for({"size": 50000, "w": 600, "h": 600}, {"w": 2000, "h": 2000}) == []


@pytest.mark.parametrize("bad", [dict(_OK, content_type="text/html"), dict(_OK, too_large=True)])
def test_check_falls_back_when_full_size_is_unusable(tmp_path, monkeypatch, bad):
    row = _fallback_check(tmp_path, monkeypatch, {"https://y.edu/a.jpg": bad, "https://y.edu/a-300x300.jpg": dict(_OK, md5="t", ahash="t")})
    assert (row["new_url"], row["auto_reject"]) == ("https://y.edu/a-300x300.jpg", "")


def test_check_drops_a_proposal_when_the_photo_changed_since(tmp_path, monkeypatch, capsys):
    import json
    import photo_refresh as rf
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    fr.write_csv(str(tmp_path / "inventory.csv"), [{"slug": "a", "image_url": "https://y.edu/z.jpg"}], ["slug", "image_url"])
    fr.write_csv(str(tmp_path / "changes.csv"), [{"slug": "a", "old_url": "https://y.edu/x.jpg", "new_url": "https://y.edu/y.jpg"}],
                 rf.CHANGES_FIELDS)
    (tmp_path / "hash_cache.json").write_text(json.dumps({"https://y.edu/z.jpg": _OK}))
    fr.cmd_check()
    assert fr.read_csv(str(tmp_path / "proposed.csv")) == [] and "changed since: a" in capsys.readouterr().out


def test_unsafe_url_forms_and_addresses():
    pub = _resolver("93.184.216.34")
    assert not fr.is_safe_fetch_url("http://127.0.0.1\\@y.edu/a.jpg", pub)
    assert not fr.is_safe_fetch_url("http://y.edu@z.edu/a.jpg", pub)
    for ip in ("64:ff9b::7f00:1", "::7f00:1", "224.0.0.1"):
        assert not fr.is_safe_fetch_url("http://y.edu/a.jpg", _resolver(ip))
    assert fr.is_safe_fetch_url("http://y.edu/a.jpg", _resolver("64:ff9b::5db8:d822", "2606:2800:220:1::1"))


def test_guarded_session_checks_the_address_it_connects_to():
    """DNS rebinding: the URL check sees a public address, the connection a loopback one."""
    import http.server, threading, requests
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path); self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()
        def log_message(self, *a): pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s = fr.guard_session(requests.Session())
        url = f"http://localhost:{srv.server_port}/a.jpg"
        assert fr.fetch_facts_one(s, url, _resolver("93.184.216.34")) == {"status": None, "unsafe": True}
        assert hits == []
    finally:
        srv.shutdown()
        srv.server_close()
