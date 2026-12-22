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
