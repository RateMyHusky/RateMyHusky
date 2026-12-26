"""
Stage 2 of the professor photo refresh: build the agent queue.

Selects professors with no photo or an old/unconfirmed photo, orders them by
page views, packs them into college-grouped batches of 15, and writes one
batch JSON and one prompt per batch under output_data/photo_refresh/.

Usage:
    python build_photo_queue.py [--shown-only] [--min-views N]

Operator flow (authoritative; the other photo_* scripts point here). Run from backend/,
OUT = output_data/photo_refresh:
  1. photo_inventory.py
  2. photo_refresh.py refetch (add --fresh on the first run of a new refresh)
  3. photo_refresh.py directory
  4. fold_photo_results.py check
  5. photo_review_page.py; review in a browser, export rejects.json into OUT
  6. photo_load.py prepare
  7. focus step, in the Python 3.11 venv (mediapipe): back up output_data/focus_review.csv;
     compute_focus.py --input OUT/approved.csv -o OUT/approved_focus.csv; copy the new
     output_data/focus_review.csv to OUT/focus_review.csv; restore the backup
  8. photo_load.py plan
  9. python photo_thumbs.py --input OUT/approved.csv, then commit frontend/public/photos/ and
     deploy it. Do this before apply: browsers keep a missing thumbnail's 404 for 30 days
 10. photo_load.py apply (the user only; it writes to prod)
 11. python -m pipeline.run (rebuild the catalog)
 12. python photo_thumbs.py --prune, then commit frontend/public/photos/
Agent loop, for people the steps above could not fix:
  a. export Google Analytics views to OUT/views.csv (columns slug,views; pagePath
     /professors/<slug>, screenPageViews, last 90 days)
  b. python build_photo_queue.py --shown-only --min-views 2 (refuses while an agent result is
     unfolded; fold first). --shown-only keeps only professors in professors_catalog (the
     site's shown set; one read-only prod SELECT). --min-views N keeps only slugs with at least
     N views in views.csv (error if views.csv is missing). Waves target shown professors with
     2+ views in the last 90 days.
  c. agent waves, then fold_photo_results.py fold, then check, then steps 5 to 12 again
Agent waves: dispatch 4 agents at a time, about 15 per fresh `claude` session (the ~200
WebSearch/session budget is shared by all agents), and stop dispatching as soon as one
replies BUDGET. At most 4 agents may hit NEU sites at once across all sessions. Each agent
gets the line "Read your instructions from <OUT>/prompts/<id>.txt". queue_state.json
tracks done batches. People a cut-short agent marked "searched": false are queued again.
Deleting an entry from OUT/hash_cache.json forces that image to be checked again.
"""

import argparse
import glob
import json
import os
import re
import sys

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from photo_inventory import (  # noqa: E402
    AGE_CUTOFF, OUT, is_rejected, load_applied, load_rejects, loaded_slugs, read_csv)
from photo_research import aliases_for, build_alias_index  # noqa: E402
from pipeline.names import normalize_name  # noqa: E402

_HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(_HERE, "photo_prompt_v2.txt")
SITEMAP_URL = "https://cos.northeastern.edu/nucos-faculty-sitemap.xml"

PROFILE = {
    "camd": "https://camd.northeastern.edu/people/<first>-<last>/",
    "engineering": "https://coe.northeastern.edu/people/<last>-<first>/",
    "health_sciences": "https://bouve.northeastern.edu/directory/<first>-<last>/",
    "khoury": "https://www.khoury.northeastern.edu/people/<first>-<last>/",
    "professional_studies": "https://cps.northeastern.edu/faculty/<first>-<last>/ (also https://bouve.northeastern.edu/directory/<first>-<last>/)",
}


def college_slug(college):
    return re.sub(r"[^a-z0-9]+", "_", college.lower()).strip("_")


def select_queue(inventory, refetch_outcome, proposed, applied, fuzzy, idx=None):
    if idx is None:
        idx = build_alias_index()
    out = []
    for r in inventory:
        slug = r["slug"]
        if slug in proposed or slug in applied:
            continue
        year = int(r["photo_year"]) if str(r.get("photo_year") or "") else ""
        if not r.get("image_url"):
            mode = "missing"
        elif year != "" and year <= AGE_CUTOFF:
            mode = "old"
        elif year == "" and refetch_outcome.get(slug) != "same":
            mode = "old"
        else:
            continue
        own = normalize_name(r["name"])
        out.append({
            "name": r["name"], "slug": slug, "department": r["department"], "college": r["college"],
            "aliases": sorted(aliases_for(r["name"], idx) - {own}),
            "mode": mode, "current_url": r.get("image_url") or "", "current_year": year,
            "current_source": r.get("source_page") or "", "existing_source": fuzzy.get(slug, ""),
        })
    return out


def order_queue(items, views):
    return sorted(items, key=lambda i: (-views.get(i["slug"], 0), i["mode"] != "missing", i["name"]))


def filter_queue(items, shown=None, views=None, min_views=0):
    """Keep items whose slug is in `shown` (when given) and has >= min_views views."""
    if shown is not None:
        items = [i for i in items if i["slug"] in shown]
    if min_views > 0:
        views = views or {}
        items = [i for i in items if views.get(i["slug"], 0) >= min_views]
    return items


def _shown_slugs():
    from pipeline.db import connect
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT slug FROM professors_catalog")
            return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


def pack_batches(items, size=15, start=0):
    open_, emitted = {}, []
    for rank, it in enumerate(items):
        open_.setdefault(it["college"], []).append((rank, it))
        if len(open_[it["college"]]) == size:
            emitted.append(_flush(open_, it["college"]))
    emitted += [_flush(open_, c) for c in list(open_) if open_[c]]
    emitted.sort(key=lambda e: e[0])
    return [(f"{college_slug(c)}_{n:03d}", its) for n, (_, c, its) in enumerate(emitted, start)]


def _flush(open_, college):
    group, open_[college] = open_[college], []
    return group[0][0], college, [it for _, it in group]


def render_prompt(template, batch_id, batch_path, result_path, site_hint):
    return (template.replace("{BATCH}", batch_path).replace("{RESULT}", result_path)
            .replace("{N}", batch_id).replace("{SITE}", site_hint))


def proposed_slugs(changes, proposed_rows, rejects):
    """Slugs that already have a usable proposal: in changes.csv, minus
    auto-rejected rows and human-rejected slugs, so those people reach agents."""
    auto_rejected = {r["slug"] for r in proposed_rows if r.get("auto_reject")}
    return {r["slug"] for r in changes} - auto_rejected - set(rejects)


KEPT_STATES = ("done", "bad", "orphan")


def _result_ids(batch_dir):
    return [os.path.basename(p)[:-len(".result.json")]
            for p in glob.glob(os.path.join(batch_dir, "*.result.json"))]


def next_counter(state, batch_dir=None):
    """1 + the highest batch counter ever used (state entries and existing
    batches/*.result.json names), or 0."""
    ids = list(state) + (_result_ids(batch_dir) if batch_dir else [])
    nums = [int(bid.rsplit("_", 1)[1]) for bid in ids]
    return max(nums) + 1 if nums else 0


def unfolded_results(state, batch_dir):
    """Ids with a result file that fold has not consumed."""
    return sorted(bid for bid in _result_ids(batch_dir) if state.get(bid) not in KEPT_STATES)


def stale_ids(state):
    return [bid for bid, st in state.items() if st not in KEPT_STATES]


def searched_slugs(state, batch_dir):
    """Slugs in batch files whose state is done: already searched, so not re-queued. People the
    agent marked "searched": false (its budget ran out) are left out."""
    slugs = set()
    for bid, st in state.items():
        path = os.path.join(batch_dir, f"{bid}.json")
        if st == "done" and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                items = json.load(f)
            result_path = os.path.join(batch_dir, f"{bid}.result.json")
            results = [{}] * len(items)
            if os.path.exists(result_path):
                with open(result_path, encoding="utf-8") as f:
                    results = json.load(f)
            slugs |= {i["slug"] for i, r in zip(items, results) if r.get("searched") is not False}
    return slugs


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def cos_hit(p, locs):
    names = [p["name"]] + (p.get("aliases") or [])
    cands = [_slug(x) for x in names] + [_slug(x.split()[0] + " " + x.split()[-1]) for x in names if x.split()]
    first, last = _slug(p["name"].split()[0]), _slug(p["name"].split()[-1])
    return (next((c for c in cands if c in locs), None)
            or next((l for l in sorted(locs) if l.startswith(first + "-") and l.endswith("-" + last)), None))


def site_hint(college, items, locs):
    c = college_slug(college)
    if c == "science":
        hits = [f"- {p['name']}: https://cos.northeastern.edu/people/{h}/" for p in items if (h := cos_hit(p, locs))]
        return ("KNOWN COLLEGE OF SCIENCE PROFILES (confirmed in its sitemap), fetch these first:\n"
                + ("\n".join(hits) or "- (none in this file)")
                + "\nFor everyone else, guessed https://cos.northeastern.edu/people/<first>-<last>/ URLs usually 404 "
                "and the site rate-limits (429). Try at most ONE guessed COS URL per person; never retry a COS URL "
                "that returned 404 or 429.")
    if c in PROFILE:
        return (f"LIKELY NEU PROFILE URL for this college: {PROFILE[c]}. Fetch it first for each person "
                "(also with short forms of the first name). Also check "
                "https://news.northeastern.edu/faculty-experts/<first>-<last>/ when the profile is missing.")
    return ("No known profile URL pattern for this college. Search the department's faculty page and "
            "https://news.northeastern.edu/faculty-experts/<first>-<last>/.")


def _load_cos_locs():
    path = os.path.join(OUT, "cos_sitemap.xml")
    if not os.path.exists(path):
        from photo_scrape import make_session
        from photo_refresh import get_with_backoff
        resp = get_with_backoff(make_session(), SITEMAP_URL)
        resp.raise_for_status()
        with open(path, "w", encoding="utf-8") as f:
            f.write(resp.text)
    with open(path, encoding="utf-8") as f:
        return set(re.findall(r"<loc>https://cos.northeastern.edu/people/([^/<]+)/?</loc>", f.read()))


def _read_optional(name):
    path = os.path.join(OUT, name)
    return read_csv(path) if os.path.exists(path) else []


def _by_mode(items):
    by_mode = {}
    for i in items:
        by_mode[i["mode"]] = by_mode.get(i["mode"], 0) + 1
    return by_mode


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shown-only", action="store_true", help="keep only slugs in professors_catalog")
    ap.add_argument("--min-views", type=int, default=0, help="keep only slugs with at least N views")
    args = ap.parse_args(argv)
    inventory = read_csv(os.path.join(OUT, "inventory.csv"))
    outcome = {r["slug"]: r["outcome"] for r in _read_optional("refetch.csv")}
    fuzzy = {r["slug"]: r["profile_url"] for r in _read_optional("directory_fuzzy.csv")}
    views_rows = _read_optional("views.csv")
    if not views_rows:
        print("WARNING: views.csv missing or empty; ordering without page views")
    if args.min_views > 0 and not views_rows:
        sys.exit("--min-views needs a non-empty views.csv in OUT (export Google Analytics views first)")
    views = {r["slug"]: int(r["views"]) for r in views_rows}
    rejects = load_rejects(os.path.join(OUT, "rejects.json"))
    loaded = load_applied(OUT)
    changes = [r for r in _read_optional("changes.csv") if not is_rejected(loaded, r["slug"], r["new_url"])]
    proposed = proposed_slugs(changes, _read_optional("proposed.csv"), rejects)
    applied, undone = loaded_slugs(OUT)

    state_path = os.path.join(OUT, "queue_state.json")
    state = {}
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    batch_dir = os.path.join(OUT, "batches")
    unfolded = unfolded_results(state, batch_dir)
    if unfolded:
        sys.exit(f"Unfolded agent results exist: {unfolded[:5]}. Run fold_photo_results.py fold first.")
    applied |= searched_slugs(state, batch_dir) - undone

    queue = select_queue(inventory, outcome, proposed, applied, fuzzy)
    print(f"selected {len(queue)} {_by_mode(queue)}")
    if args.shown_only:
        queue = filter_queue(queue, shown=_shown_slugs())
        print(f"after --shown-only {len(queue)} {_by_mode(queue)}")
    if args.min_views > 0:
        queue = filter_queue(queue, views=views, min_views=args.min_views)
        print(f"after --min-views {args.min_views}: {len(queue)} {_by_mode(queue)}")
    queue = order_queue(queue, views)
    batches = pack_batches(queue, start=next_counter(state, batch_dir))
    done = [bid for bid, _ in batches if state.get(bid) == "done"]
    if done:
        sys.exit(f"Refusing to overwrite batches already marked done: {done[:5]}")

    for bid in stale_ids(state):
        for path in (os.path.join(batch_dir, f"{bid}.json"), os.path.join(OUT, "prompts", f"{bid}.txt")):
            if os.path.exists(path):
                os.remove(path)
        state[bid] = "dropped"   # keeps its number taken: its agent may still write a result

    template = open(TEMPLATE, encoding="utf-8").read()
    locs = _load_cos_locs()
    os.makedirs(os.path.join(OUT, "batches"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "prompts"), exist_ok=True)
    for bid, items in batches:
        batch_path = os.path.join(OUT, "batches", f"{bid}.json")
        result_path = os.path.join(OUT, "batches", f"{bid}.result.json")
        with open(batch_path, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
        prompt = render_prompt(template, bid, batch_path, result_path, site_hint(items[0]["college"], items, locs))
        with open(os.path.join(OUT, "prompts", f"{bid}.txt"), "w", encoding="utf-8") as f:
            f.write(prompt)
        state.setdefault(bid, "pending")
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)

    print(f"queue {len(queue)} {_by_mode(queue)}; {len(batches)} batches")


if __name__ == "__main__":
    main()
