"""
Step 1 of the professor photo refresh: snapshot every professors row with its
photo, source page, and the year the photo was uploaded (read from a
/YYYY/MM/ or /YYYY-MM/ folder in the URL). Writes output_data/photo_refresh/inventory.csv.

Usage:
    python photo_inventory.py
"""

import csv
import glob
import json
import os
import re
import sys
from urllib.parse import urlsplit, urlunsplit

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from pipeline.names import upgrade_image_url  # noqa: E402

AGE_CUTOFF = 2020
UNDATED_FLOOR = 2023

_HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(_HERE, "output_data", "photo_refresh")
os.makedirs(OUT, exist_ok=True)

FIELDS = ["slug", "name", "origin", "department", "college", "image_url",
          "focus_x", "focus_y", "source_page", "photo_year"]

_YEAR_RE = re.compile(r"/(19\d\d|20\d\d)[/-](0[1-9]|1[0-2])/")   # WordPress and Drupal folders


# Resize/edit suffixes WordPress and the NU sites add before the extension.
_VARIANT_RE = re.compile(r"(?:-scaled|-e\d{9,}|-\d+x\d+(?:-c-[a-z]+)?)+(?=\.\w+$)", re.I)


def photo_year(url):
    m = _YEAR_RE.search(urlsplit(url or "").path)
    return int(m.group(1)) if m else None


def url_key(url):
    parts = urlsplit(url or "")
    # Drop query/fragment first: the size-suffix regex only matches at end of string.
    stripped = upgrade_image_url(urlunsplit(("", "", parts.path, "", "")))
    stripped = _VARIANT_RE.sub("", stripped)
    return urlunsplit(("https", parts.netloc.lower(), stripped, "", ""))


def _reject_keys(value):
    urls = [value] if isinstance(value, str) else (value or [])
    return {url_key(u) for u in urls}


REVIEWED = "_reviewed"   # key in rejects.json holding {slug: [url, ...]} of every card reviewed


def load_rejects(path):
    """rejects.json ({slug: [url, ...]}, or the old {slug: url}) -> {slug: {url_key, ...}}."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {slug: _reject_keys(v) for slug, v in json.load(f).items() if slug != REVIEWED}


def load_reviewed(path):
    """The photos a person has reviewed, rejected or not, in the shape load_rejects returns."""
    with open(path, encoding="utf-8") as f:
        return {slug: _reject_keys(v) for slug, v in json.load(f).get(REVIEWED, {}).items()}


def _slug_lines(path):
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def load_applied(out):
    """Photos already loaded once, undone or not, in the shape load_rejects returns."""
    applied = {}
    for load_dir in glob.glob(os.path.join(out, "loads", "*")):
        slugs = _slug_lines(os.path.join(load_dir, "applied_slugs.txt"))
        if slugs:
            for r in read_csv(os.path.join(load_dir, "UNDO.csv")):
                if r["slug"] in slugs:
                    applied.setdefault(r["slug"], set()).add(url_key(r["new_url"]))
    return applied


def loaded_slugs(out):
    """(slugs whose load still stands, slugs whose load was undone)."""
    live, undone = set(), set()
    for load_dir in sorted(glob.glob(os.path.join(out, "loads", "*"))):
        slugs = _slug_lines(os.path.join(load_dir, "applied_slugs.txt"))
        reverted = _slug_lines(os.path.join(load_dir, "undone_slugs.txt"))
        live = (live | slugs) - reverted
        undone = (undone - slugs) | reverted
    return live, undone


def is_rejected(rejects, slug, url):
    return url_key(url) in _reject_keys_of(rejects.get(slug))


def _reject_keys_of(value):
    # load_rejects gives sets of keys; raw {slug: url} or {slug: [urls]} dicts are accepted too.
    if isinstance(value, set):
        return value
    return _reject_keys(value)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def build_inventory(db_rows, source_rows):
    sources = {}
    for r in source_rows:
        page = (r.get("source_page") or "").strip()
        if r.get("image_url") and page:
            sources.setdefault(url_key(r["image_url"]), page)
    out = []
    for r in db_rows:
        url = r.get("image_url") or ""
        year = photo_year(url)
        out.append({
            "slug": r["slug"],
            "name": r.get("name") or "",
            "origin": r.get("origin") or "",
            "department": r.get("department") or "",
            "college": r.get("college") or "",
            "image_url": url,
            "focus_x": "" if r.get("focus_x") is None else r["focus_x"],
            "focus_y": "" if r.get("focus_y") is None else r["focus_y"],
            "source_page": sources.get(url_key(url), "") if url else "",
            "photo_year": "" if year is None else year,
        })
    return out


def main():
    from pipeline.db import connect

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, name, origin, department, college, image_url, "
                        "focus_x, focus_y FROM professors")
            cols = [c[0] for c in cur.description]
            db_rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()

    data = os.path.join(_HERE, "output_data")
    source_rows = (read_csv(os.path.join(data, "professor_photos.csv"))
                   + read_csv(os.path.join(data, "banner_run", "banner_photos_stage.csv")))
    for path in glob.glob(os.path.join(OUT, "loads", "*", "sources.csv")):
        source_rows += read_csv(path)
    rows = build_inventory(db_rows, source_rows)
    write_csv(os.path.join(OUT, "inventory.csv"), rows, FIELDS)

    with_photo = [r for r in rows if r["image_url"]]
    print(f"total professors: {len(rows)}")
    print(f"with photo: {len(with_photo)}")
    print(f"with source page: {sum(1 for r in with_photo if r['source_page'])}")
    print(f"photo_year <= {AGE_CUTOFF}: "
          f"{sum(1 for r in rows if r['photo_year'] != '' and r['photo_year'] <= AGE_CUTOFF)}")


if __name__ == "__main__":
    main()
