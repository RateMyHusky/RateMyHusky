"""
Professor photo refresh pipeline, stage 1: re-fetch each known source page and
see whether the headshot on it changed since we scraped it.

Usage:
    python photo_refresh.py refetch [--limit N] [--fresh]
    python photo_refresh.py directory

Writes under output_data/photo_refresh/: refetch.csv (every professor with a
source page), changes.csv (proposed changes; this stage owns stage="refetch"
rows only), refetch_progress.json (resume file; --fresh ignores it, so start each new
refresh with it). The directory command replaces
only the stage="directory" rows in changes.csv and writes directory_fuzzy.csv.
The full operator sequence is in the build_photo_queue.py docstring.
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.abspath(os.path.join(_HERE, ".."))
for _p in (_HERE, _BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pipeline.names import normalize_name, upgrade_image_url  # noqa: E402
from photo_inventory import OUT, UNDATED_FLOOR, photo_year, read_csv, url_key, write_csv  # noqa: E402
from photo_research import (  # noqa: E402
    aliases_for, build_alias_index, is_plausible_photo_url, name_matches)
from photo_scrape import (  # noqa: E402
    extract_photo_from_profile, make_session, match_prof_to_directory,
    name_to_key, scrape_all_directories, slug_variations)

REFETCH_FIELDS = ["slug", "name", "old_url", "new_url", "source_page",
                  "old_year", "new_year", "outcome"]
CHANGES_FIELDS = ["slug", "name", "old_url", "new_url", "source_page",
                  "old_year", "new_year", "reason", "stage", "fallback_url"]


def is_profile_page(source_page, name):
    """True when the page's last path segment contains the professor's last name."""
    tokens = normalize_name(name).split()
    if tokens and tokens[-1].strip(".,") in ("jr", "sr", "ii", "iii", "iv") and len(tokens) > 1:
        tokens.pop()
    last = re.sub(r"[^a-z0-9]", "", tokens[-1]) if tokens else ""
    segments = [s for s in urlsplit(source_page or "").path.split("/") if s]
    slug = re.sub(r"[^a-z0-9]", "", segments[-1].lower()) if segments else ""
    return bool(last) and last in slug


def _old_photo_on_page(old_url, html):
    """True when an <img> src/data-src/srcset/data-srcset URL has the same path (host ignored,
    size/variant suffixes stripped) as old_url. Meta tags, links and JSON-LD don't count."""
    old_path = urlsplit(url_key(old_url)).path
    for img in BeautifulSoup(html, "html.parser").find_all("img"):
        cands = [img.get("src") or "", img.get("data-src") or ""]
        for attr in ("srcset", "data-srcset"):
            cands += [c.split()[0] for c in (img.get(attr) or "").split(",") if c.split()]
        for cand in cands:
            if cand and urlsplit(url_key(urljoin("https://x/", cand))).path == old_path:
                return True
    return False


def classify_refetch(old_url, status, new_url, html=None):
    if status in (404, 410):
        return "page_gone"
    if status != 200:
        return "fetch_error"
    if html and _old_photo_on_page(old_url, html):
        return "same"
    if not new_url or not is_plausible_photo_url(new_url):
        return "no_photo_now"
    if url_key(new_url) == url_key(old_url):
        return "same"
    old_year = photo_year(old_url)
    new_year = photo_year(new_url)
    if old_year is None:
        return "updated" if new_year is None or new_year >= UNDATED_FLOOR else "older_or_unclear"
    if new_year is not None and new_year > old_year:
        return "updated"
    return "older_or_unclear"


def changes_fields(existing):
    """CHANGES_FIELDS plus any extra columns on existing rows, in first-seen order."""
    extra = []
    for r in existing:
        extra += [k for k in r if k not in CHANGES_FIELDS and k not in extra]
    return CHANGES_FIELDS + extra


def get_with_backoff(session, url, timeout=30, **kwargs):
    """GET with the shared 429 backoff (5 * attempt seconds, up to 4 attempts).
    Call it from inside fetch_all's fetch_one so the per-host limit covers it."""
    resp = None
    for attempt in range(1, 5):
        resp = session.get(url, timeout=timeout, **kwargs)
        if resp.status_code != 429:
            break
        if attempt < 4:
            time.sleep(5 * attempt)
    return resp


def fetch_all(urls, fetch_one, per_host=4):
    """Run fetch_one(url) for every url, at most per_host at once per host.
    Returns url -> whatever fetch_one returned."""
    sems = {}
    for u in urls:
        sems.setdefault(urlsplit(u).netloc.lower(), threading.Semaphore(per_host))

    def run(url):
        with sems[urlsplit(url).netloc.lower()]:
            return url, fetch_one(url)

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(run, urls))


def _load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _refetch_row(inv, status, html):
    new_url = None
    if status == 200:
        found = extract_photo_from_profile(html, inv["source_page"])
        new_url = upgrade_image_url(found) if found else None
    old_url = inv["image_url"]
    return {
        "slug": inv["slug"], "name": inv["name"],
        "old_url": old_url, "new_url": new_url or "",
        "source_page": inv["source_page"],
        "old_year": "" if photo_year(old_url) is None else photo_year(old_url),
        "new_year": "" if not new_url or photo_year(new_url) is None else photo_year(new_url),
        "outcome": ("not_profile" if status == "skip"
                    else classify_refetch(old_url, status, new_url, html)),
    }


def cmd_refetch(limit=None, fresh=False):
    everyone = read_csv(os.path.join(OUT, "inventory.csv"))
    current = {r["slug"]: r["image_url"] for r in everyone}
    inventory = [r for r in everyone if r["image_url"] and r["source_page"]]
    if limit:
        inventory = inventory[:limit]

    progress_path = os.path.join(OUT, "refetch_progress.json")
    progress = {} if fresh else _load_json(progress_path)
    todo = [r for r in inventory
            if r["slug"] not in progress or progress[r["slug"]]["outcome"] == "fetch_error"
            or progress[r["slug"]]["old_url"] != r["image_url"]]

    session = make_session()

    def fetch_one(url):
        try:
            resp = get_with_backoff(session, url)
            return resp.status_code, resp.text, resp.url
        except Exception:
            return None, "", url

    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        pages = fetch_all(sorted({r["source_page"] for r in chunk
                                  if is_profile_page(r["source_page"], r["name"])}), fetch_one)
        for inv in chunk:
            status, html = "skip", ""
            if is_profile_page(inv["source_page"], inv["name"]):
                status, html, final_url = pages[inv["source_page"]]
                if status == 200 and not is_profile_page(final_url, inv["name"]):
                    status, html = 404, ""   # a removed profile redirected to a listing or home page
            progress[inv["slug"]] = _refetch_row(inv, status, html)
        _save_json(progress_path, progress)
        print(f"{min(i + 50, len(todo))}/{len(todo)} fetched", flush=True)

    # A saved result about a photo the professor no longer has must not become a proposal.
    rows = [r for r in progress.values() if r["old_url"] == current.get(r["slug"])]
    write_csv(os.path.join(OUT, "refetch.csv"), rows, REFETCH_FIELDS)

    changes_path = os.path.join(OUT, "changes.csv")
    kept = [r for r in read_csv(changes_path) if r["stage"] != "refetch"] \
        if os.path.exists(changes_path) else []
    updated = [dict(r, reason="updated", stage="refetch")
               for r in rows if r["outcome"] == "updated"]
    write_csv(changes_path, kept + updated, changes_fields(kept))

    for outcome, n in sorted(Counter(r["outcome"] for r in rows).items()):
        print(f"{outcome}: {n}")


def _middles_conflict(a, b):
    """True when both names have a middle name or initial and the initials differ."""
    a, b = name_to_key(a).split()[1:-1], name_to_key(b).split()[1:-1]
    return bool(a and b) and a[0][0] != b[0][0]


def _names_match(name, other, idx):
    return name_matches(name, other, idx) and (
        normalize_name(other) in aliases_for(name, idx) or not _middles_conflict(name, other))


def has_namesake(name, entry, lastname_index, idx):
    """True when the directories list another person who also matches name: a different
    profile page that doesn't show the same photo."""
    last = (name_to_key(entry["name"]).split() or [""])[-1]
    return any(e["profile_url"] != entry["profile_url"]
               and not (e["photo_url"] and url_key(e["photo_url"]) == url_key(entry["photo_url"]))
               and _names_match(name, e["name"], idx)
               for e in lastname_index.get(last, []))


def strict_directory_match(name, directory_map, slug_index, idx):
    """Directory entry for name by exact key (name, aliases, first+last of each) whose
    entry name passes name_matches, or a slug variation that passes name_matches too.
    Never fuzzy. None if no entry with a plausible photo."""
    keys = []
    for variant in [name] + sorted(aliases_for(name, idx)):
        parts = name_to_key(variant).split()
        keys.append(" ".join(parts))
        if len(parts) >= 2:
            keys.append(f"{parts[0]} {parts[-1]}")
    for key in keys:
        entry = directory_map.get(key)
        if (entry and is_plausible_photo_url(entry["photo_url"])
                and _names_match(name, entry["name"], idx)):
            return entry
    for slug in slug_variations(name):
        entry = slug_index.get(slug)
        if (entry and is_plausible_photo_url(entry["photo_url"])
                and _names_match(name, entry["name"], idx)):
            return entry
    return None


def ambiguous_names(inventory):
    """name_to_key values shared by more than one slug."""
    slugs = {}
    for r in inventory:
        slugs.setdefault(name_to_key(r["name"]), set()).add(r["slug"])
    return {k for k, v in slugs.items() if len(v) > 1}


def drop_shared_matches(matches):
    """Drop every (slug, entry) whose entry (by profile_url, else photo key) matched more than one slug."""
    def ident(entry):
        return entry["profile_url"] or url_key(entry["photo_url"])
    counts = Counter(ident(e) for _, e in matches)
    return [(s, e) for s, e in matches if counts[ident(e)] == 1]


def lost_directory_slugs(old_dir_rows, todo, seen, matched):
    """Old directory slugs that are still eligible (in todo, no other-stage row) but that the
    scrape no longer found at all. Slugs that left todo or were dropped as shared leave quietly."""
    return sorted({r["slug"] for r in old_dir_rows if r["slug"] in todo and r["slug"] not in seen}
                  - set(matched))


def cmd_directory(allow_shrink=False):
    inventory = read_csv(os.path.join(OUT, "inventory.csv"))
    ambiguous = ambiguous_names(inventory)
    todo = {r["slug"]: r for r in inventory
            if not r["image_url"] and name_to_key(r["name"]) not in ambiguous}

    directory_map, slug_index, lastname_index = scrape_all_directories(make_session(), workers=4)
    idx = build_alias_index()

    changes_path = os.path.join(OUT, "changes.csv")
    existing = read_csv(changes_path) if os.path.exists(changes_path) else []
    others = [r for r in existing if r["stage"] != "directory"]
    seen = {r["slug"] for r in others}

    # Strict matches over everyone (photo or not, ambiguous or not), so an entry shared with
    # anyone else is dropped before it can go to a no-photo professor.
    strict_all, loose_by_slug = [], {}
    for r in inventory:
        entry = strict_directory_match(r["name"], directory_map, slug_index, idx)
        if entry:
            strict_all.append((r["slug"], entry))
        elif r["slug"] in todo:
            loose = match_prof_to_directory(r, directory_map, slug_index, lastname_index)
            if loose and loose.get("profile_url"):
                loose_by_slug[r["slug"]] = loose["profile_url"]

    kept = [(s, e) for s, e in drop_shared_matches(strict_all)
            if s in todo and not has_namesake(todo[s]["name"], e, lastname_index, idx)]
    dropped = sum(1 for s, _ in strict_all if s in todo) - len(kept)
    new_rows = []
    for slug, entry in kept:
        if slug not in seen:
            new_url = upgrade_image_url(entry["photo_url"])
            fallback = entry["photo_url"] if entry["photo_url"] != new_url else ""
            new_year = photo_year(new_url)
            new_rows.append({
                "slug": slug, "name": todo[slug]["name"], "old_url": "",
                "new_url": new_url, "source_page": entry["profile_url"],
                "old_year": "", "new_year": "" if new_year is None else new_year,
                "reason": "directory_match", "stage": "directory",
                "fallback_url": fallback,
            })
    fuzzy = [{"slug": s, "profile_url": u} for s, u in loose_by_slug.items()]

    old_dir = [r for r in existing if r["stage"] == "directory"]
    lost = lost_directory_slugs(old_dir, todo, seen, {s for s, _ in strict_all})
    if lost and not allow_shrink:
        print(f"REFUSING to write: {len(lost)} existing directory rows would be lost "
              f"(short scrape?). Rerun, or pass --allow-shrink.")
        print("  " + ", ".join(lost))
        sys.exit(1)

    write_csv(changes_path, others + new_rows, changes_fields(others))
    write_csv(os.path.join(OUT, "directory_fuzzy.csv"), fuzzy, ["slug", "profile_url"])
    print(f"strict: {len(kept)} ({len(new_rows)} directory rows written), fuzzy: {len(fuzzy)}, dropped shared or namesake: {dropped}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("refetch")
    p.add_argument("--limit", type=int)
    p.add_argument("--fresh", action="store_true", help="recheck every page, ignoring saved progress")
    sub.add_parser("directory").add_argument("--allow-shrink", action="store_true")
    args = ap.parse_args()
    if args.cmd == "refetch":
        cmd_refetch(args.limit, args.fresh)
    elif args.cmd == "directory":
        cmd_directory(args.allow_shrink)


if __name__ == "__main__":
    main()
