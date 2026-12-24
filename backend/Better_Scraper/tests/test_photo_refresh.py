import os, sys, threading, time
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_refresh as rf
import photo_research as pr

OLD = "https://x.edu/wp-content/uploads/2018/02/doe.jpg"


def test_classify_refetch():
    assert rf.classify_refetch(OLD, 404, None) == "page_gone"
    assert rf.classify_refetch(OLD, 410, None) == "page_gone"
    assert rf.classify_refetch(OLD, 503, None) == "fetch_error"
    assert rf.classify_refetch(OLD, None, None) == "fetch_error"
    assert rf.classify_refetch(OLD, 200, None) == "no_photo_now"
    assert rf.classify_refetch(OLD, 200, "https://x.edu/wp-content/uploads/2018/02/doe-300x300.jpg") == "same"
    assert rf.classify_refetch(OLD, 200, "https://x.edu/wp-content/uploads/2024/08/doe.jpg") == "updated"
    assert rf.classify_refetch(OLD, 200, "https://x.edu/wp-content/uploads/2016/01/doe2.jpg") == "older_or_unclear"
    assert rf.classify_refetch(OLD, 200, "https://x.edu/profiles/doe2.jpg") == "older_or_unclear"   # undated new vs dated old


def test_classify_refetch_undated_old_takes_page_change():
    old = "https://coe.northeastern.edu/wp-content/uploads/profiles/ece/kimani-j.jpg"
    assert rf.classify_refetch(old, 200, "https://coe.northeastern.edu/wp-content/uploads/profiles/ece/kimani-j2.jpg") == "updated"


def test_classify_refetch_rejects_placeholder():
    assert rf.classify_refetch(OLD, 200, "https://x.edu/wp-content/uploads/2024/01/Placeholder-Headshot.jpg") == "no_photo_now"


def test_fetch_all_caps_per_host():
    lock = threading.Lock()
    live = {"a.edu": 0, "b.edu": 0}
    peak = {"a.edu": 0, "b.edu": 0}

    def fetch_one(url):
        host = url.split("/")[2]
        with lock:
            live[host] += 1
            peak[host] = max(peak[host], live[host])
        time.sleep(0.05)
        with lock:
            live[host] -= 1
        return (200, url)

    urls = [f"https://a.edu/{i}" for i in range(12)] + [f"https://b.edu/{i}" for i in range(4)]
    out = rf.fetch_all(urls, fetch_one)
    assert set(out) == set(urls)
    assert out[urls[0]] == (200, urls[0])
    assert peak["a.edu"] <= 4
    assert peak["a.edu"] > 1


def test_is_profile_page():
    assert rf.is_profile_page("https://cos.northeastern.edu/people/adam-cooper/", "Adam Cooper")
    assert not rf.is_profile_page("https://coe.northeastern.edu/", "Abby Koppes")
    assert not rf.is_profile_page(
        "https://news.northeastern.edu/2023/07/03/digital-marketing-small-business-women-who-empower/",
        "Adebukola Ajao")
    assert not rf.is_profile_page(
        "https://coe.northeastern.edu/academics-experiential-learning/undergraduate-studies/first-year-engineering/first-year-faculty/",
        "Adetoun Yeaman")
    assert rf.is_profile_page("https://cssh.northeastern.edu/faculty/shariq-mohammed/", "Abdul Shariq Mohammed")
    assert rf.is_profile_page("https://x.edu/people/john-smith/", "John Smith Jr.")


def test_classify_refetch_old_photo_still_on_page_is_same():
    old = "https://d.net/wp-content/uploads/2019/01/AdamFeldman_1-1.png"
    html = '<img src="https://d.net/wp-content/uploads/2019/01/AdamFeldman_1-1-300x300.png">'
    new = "https://d.net/wp-content/uploads/2023/09/other.jpg"
    assert rf.classify_refetch(old, 200, new, html) == "same"
    assert rf.classify_refetch(old, 200, new, "<html></html>") == "updated"
    assert rf.classify_refetch(old, 404, new, html) == "page_gone"


def test_old_stem_only_in_meta_and_link_is_not_same():
    old = "https://x.edu/wp-content/uploads/2017/11/adam-cooper.jpg"
    new = "https://x.edu/wp-content/uploads/2019/12/AdamCooper191112.jpg"
    html = ('<meta property="og:image" content="https://x.edu/wp-content/uploads/2017/11/adam-cooper.jpg">'
            '<a href="https://x.edu/wp-content/uploads/2017/11/adam-cooper.jpg">x</a>'
            '<img src="https://x.edu/wp-content/uploads/2019/12/AdamCooper191112.jpg">')
    assert rf.classify_refetch(old, 200, new, html) == "updated"


def test_old_stem_in_img_srcset_is_same():
    old = "https://x.edu/wp-content/uploads/2017/11/adam-cooper.jpg"
    new = "https://x.edu/wp-content/uploads/2019/12/other.jpg"
    html = '<img srcset="https://x.edu/wp-content/uploads/2017/11/adam-cooper-300x300.jpg 300w">'
    assert rf.classify_refetch(old, 200, new, html) == "same"


def test_reused_filename_in_new_folder_is_updated():
    old = "https://x.edu/wp-content/uploads/2018/02/doe.jpg"
    new = "https://x.edu/wp-content/uploads/2024/08/doe.jpg"
    html = '<img src="https://x.edu/wp-content/uploads/2024/08/doe.jpg">'
    assert rf.classify_refetch(old, 200, new, html) == "updated"


def test_old_path_in_srcset_variant_is_same():
    old = "https://x.edu/wp-content/uploads/2018/02/doe.jpg"
    new = "https://x.edu/wp-content/uploads/2024/08/other.jpg"
    html = '<img srcset="/wp-content/uploads/2018/02/doe-300x300.jpg 300w, /wp-content/uploads/2018/02/doe-600x600.jpg 600w">'
    assert rf.classify_refetch(old, 200, new, html) == "same"


E = lambda n, slug: {"name": n, "photo_url": f"https://x.edu/wp-content/uploads/2025/01/{slug}.jpg", "profile_url": f"https://x.edu/people/{slug}/"}


def test_strict_match_exact_and_first_last():
    dm = {"jonathan p bell": E("Jonathan P. Bell", "jonathan-bell")}
    idx = pr.build_alias_index()
    assert rf.strict_directory_match("Jonathan P. Bell", dm, {}, idx)["profile_url"].endswith("jonathan-bell/")
    dm2 = {"jonathan bell": E("Jonathan Bell", "jonathan-bell")}
    assert rf.strict_directory_match("Jonathan Quincy Bell", dm2, {}, idx) is not None


def test_strict_match_rejects_fuzzy_first_name():
    idx = pr.build_alias_index()
    dm = {"denise smith": E("Denise Smith", "denise-smith")}
    assert rf.strict_directory_match("Dee Smith", dm, {}, idx) is None
    assert rf.strict_directory_match("Xiaotao Li", {"xiaoping li": E("Xiaoping Li", "xiaoping-li")}, {}, idx) is None


def test_strict_slug_match_requires_name_match():
    idx = pr.build_alias_index()
    si = {"bell-jonathan": E("Bell, Jon", "bell-jonathan")}
    assert rf.strict_directory_match("Jonathan Bell", {}, si, idx) is None


def test_ambiguous_name_skipped():
    inv_rows = [{"slug": "jane-doe", "name": "Jane Doe"}, {"slug": "jane-doe-2", "name": "Jane Doe"}, {"slug": "al-x", "name": "Al X"}]
    assert rf.ambiguous_names(inv_rows) == {"jane doe"}


def test_shared_directory_entry_dropped():
    idx = pr.build_alias_index()
    dm = {"john smith": E("John Smith", "john-smith")}
    names = {"john-smith": "John Smith", "john-a-smith": "John A Smith", "john-b-smith": "John B. Smith"}
    ms = [(s, rf.strict_directory_match(n, dm, {}, idx)) for s, n in names.items()]
    assert all(e is not None for _, e in ms)
    assert rf.drop_shared_matches(ms) == []


def test_unique_directory_match_survives():
    e = E("Al X", "al-x")
    assert rf.drop_shared_matches([("al-x", e), ("bo-y", E("Bo Y", "bo-y"))]) != []
    assert rf.drop_shared_matches([("al-x", e)]) == [("al-x", e)]


def test_key_match_requires_name_match():
    idx = pr.build_alias_index()
    assert rf.strict_directory_match("Mary-Jane Doe", {"maryjane doe": E("Maryjane Doe", "maryjane-doe")}, {}, idx) is None


def test_changes_fields_keeps_extra_columns():
    existing = [{"slug": "a", "stage": "agent", "photo_date": "2024", "confidence": "high"},
                {"slug": "b", "stage": "agent", "confidence": "low", "source_tier": "dept"}]
    fields = rf.changes_fields(existing)
    assert fields[:len(rf.CHANGES_FIELDS)] == rf.CHANGES_FIELDS
    assert fields[len(rf.CHANGES_FIELDS):] == ["photo_date", "confidence", "source_tier"]
    assert rf.changes_fields([]) == rf.CHANGES_FIELDS


def test_changes_rewrite_preserves_agent_row(tmp_path):
    import photo_inventory as inv
    p = str(tmp_path / "changes.csv")
    row = {"slug": "a", "stage": "agent", "photo_date": "2024", "confidence": "high"}
    inv.write_csv(p, [row], rf.changes_fields([row]))
    existing = inv.read_csv(p)
    inv.write_csv(p, existing, rf.changes_fields(existing))
    back = inv.read_csv(p)[0]
    assert (back["photo_date"], back["confidence"]) == ("2024", "high")


INV_FIELDS = ["slug", "name", "image_url", "source_page"]


def _run_directory(tmp_path, monkeypatch, inventory, directory_map, existing=None):
    import photo_inventory as inv
    monkeypatch.setattr(rf, "OUT", str(tmp_path))
    monkeypatch.setattr(rf, "make_session", lambda: None)
    monkeypatch.setattr(rf, "scrape_all_directories", lambda s, workers=4: (directory_map, {}, {}))
    monkeypatch.setattr(rf, "match_prof_to_directory", lambda *a: None)
    inv.write_csv(str(tmp_path / "inventory.csv"), inventory, INV_FIELDS)
    if existing is not None:
        inv.write_csv(str(tmp_path / "changes.csv"), existing, rf.changes_fields(existing))
    rf.cmd_directory()
    return inv.read_csv(str(tmp_path / "changes.csv"))


def test_directory_entry_shared_with_photo_holder_is_dropped(tmp_path, monkeypatch):
    inventory = [{"slug": "john-smith", "name": "John Smith", "image_url": "", "source_page": ""},
                 {"slug": "john-a-smith", "name": "John A Smith", "image_url": "https://x.edu/has.jpg", "source_page": "p"}]
    rows = _run_directory(tmp_path, monkeypatch, inventory, {"john smith": E("John Smith", "john-smith")})
    assert rows == []


def test_directory_row_stores_full_size_url(tmp_path, monkeypatch):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "", "source_page": ""}]
    entry = dict(E("Al X", "al-x"), photo_url="https://x.edu/wp-content/uploads/2025/01/al-x-300x300.jpg")
    rows = _run_directory(tmp_path, monkeypatch, inventory, {"al x": entry})
    assert rows[0]["new_url"] == "https://x.edu/wp-content/uploads/2025/01/al-x.jpg"
    assert rows[0]["new_year"] == "2025"


def test_directory_rerun_replaces_directory_rows_keeps_others(tmp_path, monkeypatch):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "", "source_page": ""},
                 {"slug": "bo-y", "name": "Bo Y", "image_url": "", "source_page": ""},
                 {"slug": "cy-z", "name": "Cy Z", "image_url": "", "source_page": ""}]
    existing = [
        {"slug": "al-x", "name": "Al X", "new_url": "https://x.edu/stale-300x300.jpg", "stage": "directory"},
        {"slug": "bo-y", "name": "Bo Y", "new_url": "https://x.edu/r.jpg", "stage": "refetch"},
        {"slug": "cy-z", "name": "Cy Z", "new_url": "https://x.edu/a.jpg", "stage": "agent", "confidence": "high"}]
    dm = {"al x": E("Al X", "al-x"), "bo y": E("Bo Y", "bo-y"), "cy z": E("Cy Z", "cy-z")}
    rows = _run_directory(tmp_path, monkeypatch, inventory, dm, existing)
    by = {r["slug"]: r for r in rows}
    assert by["al-x"]["new_url"] == "https://x.edu/wp-content/uploads/2025/01/al-x.jpg"
    assert (by["bo-y"]["stage"], by["cy-z"]["stage"], by["cy-z"]["confidence"]) == ("refetch", "agent", "high")
    assert len(rows) == 3          # no directory rows for slugs that already have refetch or agent rows


def _run_refetch(tmp_path, monkeypatch, inventory, progress=None, limit=None):
    import json
    import photo_inventory as inv
    monkeypatch.setattr(rf, "OUT", str(tmp_path))
    monkeypatch.setattr(rf, "make_session", lambda: None)
    monkeypatch.setattr(rf, "fetch_all", lambda urls, fn: {u: (404, "", u) for u in urls})
    inv.write_csv(str(tmp_path / "inventory.csv"), inventory, INV_FIELDS)
    if progress is not None:
        (tmp_path / "refetch_progress.json").write_text(json.dumps(progress))
    rf.cmd_refetch(limit)
    return inv.read_csv(str(tmp_path / "refetch.csv"))


def _inv(slug, url="https://x.edu/wp-content/uploads/2018/02/a.jpg"):
    return {"slug": slug, "name": slug.replace("-", " ").title(),
            "image_url": url, "source_page": f"https://x.edu/people/{slug}/"}


def test_refetch_limit_after_full_run_keeps_all_rows(tmp_path, monkeypatch):
    inventory = [_inv("al-xa"), _inv("bo-yb"), _inv("cy-zc")]
    assert len(_run_refetch(tmp_path, monkeypatch, inventory)) == 3
    assert len(_run_refetch(tmp_path, monkeypatch, inventory, limit=1)) == 3


def test_refetch_reuses_progress_only_when_old_url_matches(tmp_path, monkeypatch):
    inventory = [_inv("al-xa", "https://x.edu/wp-content/uploads/2019/02/new.jpg")]
    stale = {"al-xa": {"slug": "al-xa", "name": "Al Xa", "old_url": "https://x.edu/old.jpg", "new_url": "",
                       "source_page": "p", "old_year": "", "new_year": "", "outcome": "same"}}
    rows = _run_refetch(tmp_path, monkeypatch, inventory, progress=stale)
    assert (rows[0]["old_url"], rows[0]["outcome"]) == ("https://x.edu/wp-content/uploads/2019/02/new.jpg", "page_gone")


def test_directory_row_records_thumbnail_as_fallback(tmp_path, monkeypatch):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "", "source_page": ""},
                 {"slug": "bo-y", "name": "Bo Y", "image_url": "", "source_page": ""}]
    thumb = "https://x.edu/wp-content/uploads/2025/01/al-x-300x300.jpg"
    plain = "https://x.edu/wp-content/uploads/2025/01/bo-y.jpg"
    dmap = {"al x": dict(E("Al X", "al-x"), photo_url=thumb), "bo y": dict(E("Bo Y", "bo-y"), photo_url=plain)}
    rows = {r["slug"]: r for r in _run_directory(tmp_path, monkeypatch, inventory, dmap)}
    assert rows["al-x"]["fallback_url"] == thumb
    assert rows["bo-y"]["fallback_url"] == ""


def test_lost_directory_slugs_counts_only_eligible_slugs_the_scrape_missed():
    old = [{"slug": s, "stage": "directory"} for s in "abcd"]
    todo = {"a": 1, "b": 1, "c": 1}          # d left the no-photo pool
    assert rf.lost_directory_slugs(old, todo, seen={"c"}, matched={"a"}) == ["b"]
    assert rf.lost_directory_slugs(old, todo, seen={"c"}, matched={"a", "b"}) == []


def test_short_directory_scrape_refuses_and_writes_nothing(tmp_path, monkeypatch, capsys):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "", "source_page": ""},
                 {"slug": "bo-y", "name": "Bo Y", "image_url": "", "source_page": ""}]
    existing = [{"slug": "al-x", "name": "Al X", "new_url": "https://x.edu/a.jpg", "stage": "directory"},
                {"slug": "bo-y", "name": "Bo Y", "new_url": "https://x.edu/b.jpg", "stage": "directory"}]
    import pytest
    with pytest.raises(SystemExit) as e:
        _run_directory(tmp_path, monkeypatch, inventory, {"al x": E("Al X", "al-x")}, existing)
    assert e.value.code != 0
    assert "bo-y" in capsys.readouterr().out
    import photo_inventory as inv
    assert len(inv.read_csv(str(tmp_path / "changes.csv"))) == 2
    assert not (tmp_path / "directory_fuzzy.csv").exists()


def test_allow_shrink_overrides_refusal(tmp_path, monkeypatch):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "", "source_page": ""},
                 {"slug": "bo-y", "name": "Bo Y", "image_url": "", "source_page": ""}]
    existing = [{"slug": "bo-y", "name": "Bo Y", "new_url": "https://x.edu/b.jpg", "stage": "directory"}]
    import photo_inventory as inv
    monkeypatch.setattr(rf, "OUT", str(tmp_path))
    monkeypatch.setattr(rf, "make_session", lambda: None)
    monkeypatch.setattr(rf, "scrape_all_directories", lambda s, workers=4: ({"al x": E("Al X", "al-x")}, {}, {}))
    monkeypatch.setattr(rf, "match_prof_to_directory", lambda *a: None)
    inv.write_csv(str(tmp_path / "inventory.csv"), inventory, INV_FIELDS)
    inv.write_csv(str(tmp_path / "changes.csv"), existing, rf.changes_fields(existing))
    rf.cmd_directory(allow_shrink=True)
    assert [r["slug"] for r in inv.read_csv(str(tmp_path / "changes.csv"))] == ["al-x"]


def test_directory_slug_that_gained_a_photo_leaves_quietly(tmp_path, monkeypatch):
    inventory = [{"slug": "al-x", "name": "Al X", "image_url": "https://x.edu/new.jpg", "source_page": ""},
                 {"slug": "bo-y", "name": "Bo Y", "image_url": "", "source_page": ""}]
    existing = [{"slug": "al-x", "name": "Al X", "new_url": "https://x.edu/new.jpg", "stage": "directory"}]
    rows = _run_directory(tmp_path, monkeypatch, inventory, {"bo y": E("Bo Y", "bo-y")}, existing)
    assert [r["slug"] for r in rows] == ["bo-y"]


def test_directory_slug_now_shared_is_dropped_not_kept(tmp_path, monkeypatch):
    inventory = [{"slug": "john-smith", "name": "John Smith", "image_url": "", "source_page": ""},
                 {"slug": "john-a-smith", "name": "John A Smith", "image_url": "https://x.edu/has.jpg", "source_page": "p"}]
    existing = [{"slug": "john-smith", "name": "John Smith", "new_url": "https://x.edu/s.jpg", "stage": "directory"}]
    rows = _run_directory(tmp_path, monkeypatch, inventory, {"john smith": E("John Smith", "john-smith")}, existing)
    assert rows == []


def test_undated_old_photo_is_not_replaced_by_an_old_upload():
    old = "https://coe.northeastern.edu/wp-content/uploads/profiles/coe/doe.jpg"
    assert rf.classify_refetch(old, 200, "https://x.edu/wp-content/uploads/2012/04/doe.jpg") == "older_or_unclear"
    assert rf.classify_refetch(old, 200, "https://x.edu/wp-content/uploads/2024/04/doe.jpg") == "updated"


def test_refetch_drops_saved_result_for_a_photo_since_replaced(tmp_path, monkeypatch):
    inventory = [dict(_inv("al-xa", "https://x.edu/by-hand.jpg"), source_page="")]
    saved = {"al-xa": {"slug": "al-xa", "name": "Al Xa", "old_url": "https://x.edu/old.jpg", "new_url": "https://x.edu/n.jpg",
                       "source_page": "p", "old_year": "", "new_year": "", "outcome": "updated"}}
    assert _run_refetch(tmp_path, monkeypatch, inventory, progress=saved) == []


def test_refetch_fresh_ignores_saved_results(tmp_path, monkeypatch):
    inventory = [_inv("al-xa")]
    saved = {"al-xa": dict(_inv("al-xa"), old_url=inventory[0]["image_url"], outcome="same")}
    assert _run_refetch(tmp_path, monkeypatch, inventory, progress=saved)[0]["outcome"] == "same"
    rf.cmd_refetch(fresh=True)
    import photo_inventory as inv
    assert inv.read_csv(str(tmp_path / "refetch.csv"))[0]["outcome"] == "page_gone"


def test_refetch_profile_redirected_to_a_listing_is_gone(tmp_path, monkeypatch):
    import photo_inventory as inv
    listing = '<img src="https://x.edu/wp-content/uploads/2026/02/someone-else.jpg">'
    inventory = [_inv("al-xa"), _inv("bo-yb")]
    _run_refetch(tmp_path, monkeypatch, inventory)
    final = {inventory[0]["source_page"]: "https://x.edu/people/",
             inventory[1]["source_page"]: "https://x.edu/faculty/bo-yb/"}
    monkeypatch.setattr(rf, "fetch_all", lambda urls, fn: {u: (200, listing, final[u]) for u in urls})
    rf.cmd_refetch(fresh=True)
    outcomes = {r["slug"]: r["outcome"] for r in inv.read_csv(str(tmp_path / "refetch.csv"))}
    assert outcomes == {"al-xa": "page_gone", "bo-yb": "updated"}   # a moved profile still counts
    assert [r["slug"] for r in inv.read_csv(str(tmp_path / "changes.csv"))] == ["bo-yb"]


def test_strict_match_rejects_different_middle_initial():
    idx = pr.build_alias_index()
    dm = {"john smith": E("John B. Smith", "john-smith")}
    assert rf.strict_directory_match("John A. Smith", dm, {}, idx) is None
    assert rf.strict_directory_match("John Brian Smith", dm, {}, idx) is not None


def test_has_namesake():
    idx = pr.build_alias_index()
    a, b = E("Wei Wang", "wei-wang"), dict(E("Wei Wang", "wang-wei"), photo_url="")
    assert rf.has_namesake("Wei Wang", a, {"wang": [a, b]}, idx)
    assert not rf.has_namesake("Wei Wang", a, {"wang": [a, E("Li Wang", "li-wang")]}, idx)
    assert not rf.has_namesake("Wei Wang", a, {"wang": [a, dict(b, photo_url=a["photo_url"])]}, idx)   # one person, two pages


def test_directory_skips_a_name_two_people_share(tmp_path, monkeypatch):
    import photo_inventory as inv
    a, b = E("Wei Wang", "wei-wang"), E("Wei Wang", "wang-wei")
    monkeypatch.setattr(rf, "OUT", str(tmp_path))
    monkeypatch.setattr(rf, "make_session", lambda: None)
    monkeypatch.setattr(rf, "scrape_all_directories", lambda s, workers=4: ({"wei wang": a}, {}, {"wang": [a, b]}))
    inv.write_csv(str(tmp_path / "inventory.csv"), [{"slug": "wei-wang", "name": "Wei Wang", "image_url": ""}], INV_FIELDS)
    rf.cmd_directory()
    assert inv.read_csv(str(tmp_path / "changes.csv")) == []
