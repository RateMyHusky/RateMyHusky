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
