import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_inventory as inv


def test_photo_year_reads_upload_path():
    assert inv.photo_year("https://s44427.pcdn.co/wp-content/uploads/2024/06/Mitra.jpg") == 2024
    assert inv.photo_year("https://coe.northeastern.edu/wp-content/uploads/profiles/ece/kimani-j.jpg") is None
    assert inv.photo_year("https://x.edu/uploads/2024/13/a.jpg") is None   # not a month
    assert inv.photo_year("") is None


def test_url_key_ignores_size_suffix():
    a = "https://cssh.northeastern.edu/wp-content/uploads/2021/03/Doe-300x300.jpg"
    b = "http://CSSH.northeastern.edu/wp-content/uploads/2021/03/Doe.jpg?ver=2"
    assert inv.url_key(a) == inv.url_key(b)


def test_build_inventory_attaches_source_by_url():
    db = [{"slug": "jane-doe", "name": "Jane Doe", "origin": "rmp", "department": "History",
           "college": "CSSH", "image_url": "https://x.edu/wp-content/uploads/2018/02/doe-768x1024.jpg",
           "focus_x": 50.0, "focus_y": 30.0},
          {"slug": "jane-doe-2", "name": "Jane Doe", "origin": "banner", "department": "Biology",
           "college": "Science", "image_url": None, "focus_x": None, "focus_y": None}]
    src = [{"image_url": "https://x.edu/wp-content/uploads/2018/02/doe.jpg", "source_page": "https://x.edu/p/jane-doe/"}]
    rows = {r["slug"]: r for r in inv.build_inventory(db, src)}
    assert rows["jane-doe"]["source_page"] == "https://x.edu/p/jane-doe/"
    assert rows["jane-doe"]["photo_year"] == 2018
    assert rows["jane-doe-2"]["image_url"] == "" and rows["jane-doe-2"]["source_page"] == ""


def test_url_key_ignores_variant_suffixes():
    base = "https://cssh.northeastern.edu/wp-content/uploads/"
    assert inv.url_key(base + "2020/01/Block-Aaron-414-x-512-px-600x800-c-default.png") == \
        inv.url_key(base + "2020/01/Block-Aaron-414-x-512-px.png")
    assert inv.url_key(base + "2017/07/NU_CSSH_092624_357-scaled-e1729102430779-600x800-c-default.jpg") == \
        inv.url_key(base + "2017/07/NU_CSSH_092624_357.jpg")


def test_load_rejects_accepts_string_list_and_missing(tmp_path):
    import json
    assert inv.load_rejects(str(tmp_path / "none.json")) == {}
    p = tmp_path / "rejects.json"
    p.write_text(json.dumps({"a": "https://x/a.jpg", "b": ["https://x/b.jpg", "https://x/c.jpg"]}))
    r = inv.load_rejects(str(p))
    assert r["a"] == {inv.url_key("https://x/a.jpg")} and len(r["b"]) == 2


def test_is_rejected_matches_size_variant():
    r = {"a": {inv.url_key("https://x/wp-content/uploads/2020/a.jpg")}}
    assert inv.is_rejected(r, "a", "https://x/wp-content/uploads/2020/a-300x300.jpg")
    assert not inv.is_rejected(r, "a", "https://x/wp-content/uploads/2020/b.jpg")
    assert not inv.is_rejected(r, "zz", "https://x/wp-content/uploads/2020/a.jpg")
    assert inv.is_rejected({"a": ["https://x/a.jpg"]}, "a", "https://x/a.jpg")   # raw list shape


def test_photo_year_reads_drupal_folder():
    assert inv.photo_year("https://x.edu/files/2024-07/a.jpg") == 2024
    assert inv.photo_year("https://x.edu/files/2024-13/a.jpg") is None


def test_reviewed_photos_are_kept_apart_from_rejects(tmp_path):
    import json
    p = tmp_path / "rejects.json"
    p.write_text(json.dumps({"a": ["https://x/a.jpg"], "_reviewed": {"a": ["https://x/a.jpg"], "b": ["https://x/b.jpg"]}}))
    assert set(inv.load_rejects(str(p))) == {"a"}
    assert inv.is_rejected(inv.load_reviewed(str(p)), "b", "https://x/b-300x300.jpg")
    p.write_text("{}")
    assert inv.load_reviewed(str(p)) == {}


def test_loads_exclude_the_photo_and_undo_frees_the_person(tmp_path):
    d = tmp_path / "loads" / "1"
    d.mkdir(parents=True)
    inv.write_csv(str(d / "UNDO.csv"), [{"slug": s, "new_url": f"https://x/{s}.jpg"} for s in "abc"], ["slug", "new_url"])
    (d / "applied_slugs.txt").write_text("a\nb\n")
    (d / "undone_slugs.txt").write_text("b\n")
    applied = inv.load_applied(str(tmp_path))
    assert set(applied) == {"a", "b"} and not inv.is_rejected(applied, "a", "https://x/a2.jpg")
    assert inv.loaded_slugs(str(tmp_path)) == ({"a"}, {"b"})
