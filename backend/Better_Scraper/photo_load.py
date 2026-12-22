"""
Stage 5 of the professor photo refresh: the only script that writes to prod.

    python photo_load.py prepare        # OUT/approved.csv from proposed.csv minus rejects and applied loads
    # then, in the Python 3.11 venv (mediapipe):
    #   compute_focus.py --input OUT/approved.csv -o OUT/approved_focus.csv
    #   (it overwrites output_data/focus_review.csv; keep that as OUT/focus_review.csv)
    python photo_load.py plan           # default dry run: count + 5 samples, no DB access
    python photo_load.py apply          # backup, then one transaction (asks for a typed yes)
    python photo_load.py undo <load_dir>

Every update is guarded on the image_url the inventory saw, so a row changed
since then is skipped, not overwritten.
The full operator sequence and limits are in the build_photo_queue.py docstring.
"""

import argparse
import glob
import gzip
import os
import subprocess
import sys
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.abspath(os.path.join(_HERE, ".."))
for _p in (_HERE, _BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from photo_inventory import OUT, is_rejected, load_rejects, read_csv, url_key, write_csv  # noqa: E402

UPDATE_SQL = ("UPDATE professors SET image_url=%s, focus_x=%s, focus_y=%s "
              "WHERE slug=%s AND image_url IS NOT DISTINCT FROM %s")
UNDO_SQL = ("UPDATE professors SET image_url=%s, focus_x=%s, focus_y=%s "
            "WHERE slug=%s AND image_url = %s")

PG_DUMP = "C:/Program Files/PostgreSQL/16/bin/pg_dump.exe"
LOADS = os.path.join(OUT, "loads")
APPROVED = os.path.join(OUT, "approved.csv")
APPROVED_FOCUS = os.path.join(OUT, "approved_focus.csv")
FOCUS_REVIEW = os.path.join(OUT, "focus_review.csv")
MIN_DUMP_BYTES = 1024
UNDO_FIELDS = ["slug", "old_url", "old_focus_x", "old_focus_y", "new_url"]


def approved_rows(proposed, rejects, applied):
    return [r for r in proposed
            if not r.get("auto_reject")
            and not is_rejected(rejects, r["slug"], r["new_url"])
            and r["slug"] not in applied]


def _focus_by_key(focus):
    return {url_key(u): v for u, v in focus.items()}


def build_load(approved, inventory, focus, no_face_urls):
    """Returns (updates, undo). Rows with no focus entry, or whose photo has no face, are dropped."""
    focus = _focus_by_key(focus)
    no_face = {url_key(u) for u in no_face_urls}
    updates, undo = [], []
    for r in approved:
        key = url_key(r["new_url"])
        if key in no_face or key not in focus:
            continue
        cur = inventory[r["slug"]]
        fx, fy = focus[key]
        old = cur["image_url"] or None
        updates.append((r["new_url"], fx, fy, r["slug"], old))
        undo.append({"slug": r["slug"], "old_url": cur["image_url"],
                     "old_focus_x": cur["focus_x"], "old_focus_y": cur["focus_y"],
                     "new_url": r["new_url"]})
    return updates, undo


def missing_focus(approved, focus, no_face_urls):
    keys = set(_focus_by_key(focus)) | {url_key(u) for u in no_face_urls}
    return [r["slug"] for r in approved if url_key(r["new_url"]) not in keys]


def _applied_slugs():
    out = set()
    for path in glob.glob(os.path.join(LOADS, "*", "applied_slugs.txt")):
        with open(path, encoding="utf-8") as f:
            out.update(line.strip() for line in f if line.strip())
    return out


def _approved_now():
    proposed = read_csv(os.path.join(OUT, "proposed.csv"))
    return approved_rows(proposed, load_rejects(os.path.join(OUT, "rejects.json")), _applied_slugs())


def refilter(approved, rejects, applied):
    """Re-check approved.csv rows against rejects.json and applied loads as they are now."""
    return [r for r in approved
            if not is_rejected(rejects, r["slug"], r["new_url"]) and r["slug"] not in applied]


def check_focus_fresh(review_path, focus_path):
    """Abort when the no-face list is missing or older than the focus output it must match."""
    if not os.path.exists(review_path) or not os.path.exists(focus_path):
        sys.exit(f"Missing {review_path} or {focus_path}; run the focus step first.")
    if os.path.getmtime(review_path) < os.path.getmtime(focus_path):
        sys.exit(f"{review_path} is older than {focus_path}; re-run the focus step "
                 "(a stale review file silently disables the no-face drop).")


def ambiguous_slugs(updates, ambiguous_urls):
    """Slugs of updates whose photo has 2+ comparable faces (kept, but worth a look)."""
    keys = {url_key(u) for u in ambiguous_urls}
    return [u[3] for u in updates if url_key(u[0]) in keys]


def undo_rows(rows, applied_slugs):
    return [r for r in rows if r["slug"] in applied_slugs]


def undo_params(r):
    return (r["old_url"] or None, r["old_focus_x"] or None, r["old_focus_y"] or None,
            r["slug"], r["new_url"])


def _load_inputs():
    check_focus_fresh(FOCUS_REVIEW, APPROVED_FOCUS)
    # compute_focus reads image_url; the approved row's new_url is that column.
    approved = [{"slug": r["slug"], "new_url": r["image_url"]} for r in read_csv(APPROVED)]
    before = len(approved)
    approved = refilter(approved, load_rejects(os.path.join(OUT, "rejects.json")), _applied_slugs())
    print(f"Dropped {before - len(approved)} approved rows now rejected or already applied")
    inventory = {r["slug"]: r for r in read_csv(os.path.join(OUT, "inventory.csv"))}
    focus = {r["image_url"]: (float(r["focus_x"]), float(r["focus_y"]))
             for r in read_csv(APPROVED_FOCUS) if r.get("focus_x") and r.get("focus_y")}
    no_face = {r["image_url"] for r in read_csv(FOCUS_REVIEW) if r["reason"] == "no_face"}
    ambiguous = {r["image_url"] for r in read_csv(FOCUS_REVIEW) if r["reason"] == "ambiguous"}
    return approved, inventory, focus, no_face, ambiguous


def _plan():
    approved, inventory, focus, no_face, ambiguous = _load_inputs()
    updates, undo = build_load(approved, inventory, focus, no_face)
    skipped = missing_focus(approved, focus, no_face)
    print(f"{len(approved)} approved, {len(updates)} updates "
          f"({len(approved) - len(updates) - len(skipped)} dropped for no face, "
          f"{len(skipped)} skipped for no focus entry)")
    if skipped:
        print("  no focus entry: " + ", ".join(skipped))
    amb = ambiguous_slugs(updates, ambiguous)
    if amb:
        print(f"  ambiguous focus (2+ faces, kept; check before applying): {', '.join(amb)}")
    for u in updates[:5]:
        print(f"  {u[3]}: {u[4] or '(no photo)'} -> {u[0]}  focus=({u[1]}, {u[2]})")
    return updates, undo


def prepare():
    rows = _approved_now()
    write_csv(APPROVED, [{"name": r["name"], "image_url": r["new_url"],
                          "source_page": r["source_page"], "slug": r["slug"]} for r in rows],
              ["name", "image_url", "source_page", "slug"])
    print(f"Wrote {len(rows)} approved rows to {APPROVED}")


def _backup(path):
    from pipeline.db import database_url
    if not os.path.exists(PG_DUMP):
        sys.exit(f"pg_dump not found at {PG_DUMP}")
    url = database_url()
    env = dict(os.environ, PGSSLMODE="require")
    err_path = os.path.join(os.path.dirname(path), "pg_dump.err")
    size = 0
    with open(err_path, "wb") as errf:
        proc = subprocess.Popen([PG_DUMP, "-t", "professors", "--dbname", url],
                                stdout=subprocess.PIPE, stderr=errf, env=env)
        with gzip.open(path, "wb") as gz:
            while chunk := proc.stdout.read(65536):
                size += len(chunk)
                gz.write(chunk)
        code = proc.wait()
    with open(err_path, "rb") as f:
        err = f.read().decode(errors="replace").replace(url, "<db url>")
    with open(err_path, "w", encoding="utf-8") as f:
        f.write(err)
    if code != 0:
        sys.exit(f"pg_dump failed (exit {code}); nothing written to the DB.\n{err}")
    if size < MIN_DUMP_BYTES:
        sys.exit(f"pg_dump produced only {size} bytes; nothing written to the DB.\n{err}")


def apply():
    from pipeline.db import connect
    updates, undo = _plan()
    if not updates:
        return
    if input(f"Apply {len(updates)} updates to prod? Type yes: ").strip() != "yes":
        sys.exit("Aborted.")
    load_dir = os.path.join(LOADS, datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    os.makedirs(load_dir)
    _backup(os.path.join(load_dir, "backup.sql.gz"))
    write_csv(os.path.join(load_dir, "UNDO.csv"), undo, UNDO_FIELDS)  # safety record: every attempted row
    applied, skipped = [], []
    conn = connect()
    try:
        with conn.cursor() as cur:
            for u in updates:
                cur.execute(UPDATE_SQL, u)
                if cur.rowcount == 1:
                    applied.append(u[3])
                else:
                    skipped.append({"slug": u[3], "new_url": u[0], "expected_old_url": u[4] or ""})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    with open(os.path.join(load_dir, "applied_slugs.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(applied) + ("\n" if applied else ""))
    write_csv(os.path.join(load_dir, "skipped.csv"), skipped, ["slug", "new_url", "expected_old_url"])
    print(f"Applied {len(applied)}, skipped {len(skipped)} (row changed since inventory). Load: {load_dir}")
    print("Next: python -m pipeline.run (catalog), then python photo_thumbs.py --refresh, "
          "then commit frontend/public/photos/")


def undo(load_dir):
    from pipeline.db import connect
    with open(os.path.join(load_dir, "applied_slugs.txt"), encoding="utf-8") as f:
        applied = {line.strip() for line in f if line.strip()}
    rows = undo_rows(read_csv(os.path.join(load_dir, "UNDO.csv")), applied)
    if not rows:
        sys.exit("Nothing to revert.")
    if input(f"Revert {len(rows)} rows? Type yes: ").strip() != "yes":
        sys.exit("Aborted.")
    conn = connect()
    reverted = 0
    try:
        with conn.cursor() as cur:
            for r in rows:
                cur.execute(UNDO_SQL, undo_params(r))
                reverted += cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    print(f"Reverted {reverted} of {len(rows)} rows (rows changed since the load are left alone).")
    print("Reverted slugs stay excluded from later loads via this load's applied_slugs.txt.")
    print("Next: python -m pipeline.run (catalog), then python photo_thumbs.py --refresh, "
          "then commit frontend/public/photos/")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="plan", choices=["prepare", "plan", "apply", "undo"])
    ap.add_argument("load_dir", nargs="?")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare()
    elif a.cmd == "plan":
        _plan()
    elif a.cmd == "apply":
        apply()
    else:
        if not a.load_dir:
            ap.error("undo needs a load_dir")
        undo(a.load_dir)


if __name__ == "__main__":
    main()
