"""
Stage 5 of the professor photo refresh: the only script that writes to prod.

    python photo_load.py prepare        # OUT/approved.csv: reviewed photos minus rejects and applied loads
    # then, in the Python 3.11 venv (mediapipe):
    #   compute_focus.py --input OUT/approved.csv -o OUT/approved_focus.csv
    #   (it overwrites output_data/focus_review.csv; keep that as OUT/focus_review.csv)
    python photo_load.py plan           # default dry run: count + 5 samples, no DB access
    python photo_load.py apply          # backup, then one transaction (asks for a typed yes)
    python photo_load.py undo <load_dir> [--only slug,slug]

Every update is guarded on the image_url the proposal was made against, so a row
changed since then is skipped, not overwritten.
The full operator sequence and limits are in the build_photo_queue.py docstring.
"""

import argparse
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

from photo_inventory import (  # noqa: E402
    OUT, is_rejected, load_applied, load_rejects, load_reviewed, read_csv, url_key, write_csv)

UPDATE_SQL = ("UPDATE professors SET image_url=%s, focus_x=%s, focus_y=%s "
              "WHERE slug=%s AND NULLIF(image_url, '') IS NOT DISTINCT FROM %s")
FOCUS_SQL = "SELECT focus_x, focus_y FROM professors WHERE slug=%s FOR UPDATE"
UNDO_SQL = ("UPDATE professors SET image_url=%s, focus_x=%s, focus_y=%s "
            "WHERE slug=%s AND image_url = %s")

PG_DUMP = "C:/Program Files/PostgreSQL/16/bin/pg_dump.exe"
LOADS = os.path.join(OUT, "loads")
REJECTS = os.path.join(OUT, "rejects.json")
APPROVED = os.path.join(OUT, "approved.csv")
APPROVED_FOCUS = os.path.join(OUT, "approved_focus.csv")
FOCUS_REVIEW = os.path.join(OUT, "focus_review.csv")
MIN_DUMP_BYTES = 1024
UNDO_FIELDS = ["slug", "old_url", "old_focus_x", "old_focus_y", "new_url"]


def approved_rows(proposed, rejects, applied, reviewed):
    """(approved, unreviewed): the usable proposals, split by whether a person has reviewed them."""
    rows = refilter([r for r in proposed if not r.get("auto_reject")], rejects, applied)
    seen = [is_rejected(reviewed, r["slug"], r["new_url"]) for r in rows]
    return [r for r, s in zip(rows, seen) if s], [r for r, s in zip(rows, seen) if not s]


def drop_stale(approved, inventory):
    """(rows, changed, gone): rows still safe to load, slugs whose photo is no longer the one
    the proposal was made against, and slugs that left the professors table."""
    gone = [r["slug"] for r in approved if r["slug"] not in inventory]
    changed = [r["slug"] for r in approved
               if r["slug"] in inventory and inventory[r["slug"]]["image_url"] != r["old_url"]]
    return [r for r in approved if r["slug"] not in gone + changed], changed, gone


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


def _rejects():
    if not os.path.exists(REJECTS):
        sys.exit(f"Missing {REJECTS}; export it from the review page (check the file name).")
    return load_rejects(REJECTS)


def refilter(approved, rejects, applied):
    """Re-check approved.csv rows against rejects.json and applied loads as they are now."""
    return [r for r in approved
            if not is_rejected(rejects, r["slug"], r["new_url"])
            and not is_rejected(applied, r["slug"], r["new_url"])]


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
    rows = read_csv(APPROVED)
    if rows and "old_url" not in rows[0]:
        sys.exit(f"{APPROVED} is from an older version; run prepare again.")
    approved = [{"slug": r["slug"], "new_url": r["image_url"], "old_url": r["old_url"],
                 "source_page": r["source_page"]} for r in rows]
    before = len(approved)
    approved = refilter(approved, _rejects(), load_applied(OUT))
    print(f"Dropped {before - len(approved)} approved rows now rejected or already applied")
    inventory = {r["slug"]: r for r in read_csv(os.path.join(OUT, "inventory.csv"))}
    approved, changed, gone = drop_stale(approved, inventory)
    if changed:
        print(f"Dropped {len(changed)} whose photo changed since it was proposed: {', '.join(changed)}")
    if gone:
        print(f"Dropped {len(gone)} no longer in the inventory: {', '.join(gone)}")
    focus = {r["image_url"]: (float(r["focus_x"]), float(r["focus_y"]))
             for r in read_csv(APPROVED_FOCUS) if r.get("focus_x") and r.get("focus_y")}
    flagged = {reason: {r["image_url"] for r in read_csv(FOCUS_REVIEW) if r["reason"] == reason}
               for reason in ("no_face", "fetch_failed", "ambiguous")}
    return approved, inventory, focus, flagged


def _slugs_with(approved, urls):
    keys = {url_key(u) for u in urls}
    return [r["slug"] for r in approved if url_key(r["new_url"]) in keys]


def _plan():
    approved, inventory, focus, flagged = _load_inputs()
    bad = flagged["no_face"] | flagged["fetch_failed"]
    updates, undo = build_load(approved, inventory, focus, bad)
    print(f"{len(approved)} approved, {len(updates)} updates")
    for why, slugs in (("dropped for no face", _slugs_with(approved, flagged["no_face"])),
                       ("photo download failed, re-run the focus step", _slugs_with(approved, flagged["fetch_failed"])),
                       ("no focus entry", missing_focus(approved, focus, bad))):
        if slugs:
            print(f"  {why} ({len(slugs)}): {', '.join(slugs)}")
    amb = ambiguous_slugs(updates, flagged["ambiguous"])
    if amb:
        print(f"  ambiguous focus (2+ faces, kept; check before applying): {', '.join(amb)}")
    for u in updates[:5]:
        print(f"  {u[3]}: {u[4] or '(no photo)'} -> {u[0]}  focus=({u[1]}, {u[2]})")
    pages = {(r["slug"], r["new_url"]): r["source_page"] for r in approved}
    return updates, undo, pages


def prepare():
    rows, unreviewed = approved_rows(read_csv(os.path.join(OUT, "proposed.csv")), _rejects(),
                                     load_applied(OUT), load_reviewed(REJECTS))
    write_csv(APPROVED, [{"name": r["name"], "image_url": r["new_url"], "source_page": r["source_page"],
                          "slug": r["slug"], "old_url": r["old_url"]} for r in rows],
              ["name", "image_url", "source_page", "slug", "old_url"])
    print(f"Wrote {len(rows)} approved rows to {APPROVED}")
    if unreviewed:
        print(f"Left out {len(unreviewed)} not reviewed yet (rebuild the review page and export again): "
              + ", ".join(r["slug"] for r in unreviewed))


def _backup(path):
    from pipeline.db import database_url
    from restore_db import client_connection
    if not os.path.exists(PG_DUMP):
        sys.exit(f"pg_dump not found at {PG_DUMP}")
    dsn, env = client_connection(database_url())
    err_path = os.path.join(os.path.dirname(path), "pg_dump.err")
    size = 0
    with open(err_path, "wb") as errf:
        proc = subprocess.Popen([PG_DUMP, "-t", "professors", "--dbname", dsn],
                                stdout=subprocess.PIPE, stderr=errf, env=env)
        with gzip.open(path, "wb") as gz:
            while chunk := proc.stdout.read(65536):
                size += len(chunk)
                gz.write(chunk)
        code = proc.wait()
    with open(err_path, "rb") as f:
        err = f.read().decode(errors="replace").replace(dsn, "<db url>")
    with open(err_path, "w", encoding="utf-8") as f:
        f.write(err)
    if code != 0:
        sys.exit(f"pg_dump failed (exit {code}); nothing written to the DB.\n{err}")
    if size < MIN_DUMP_BYTES:
        sys.exit(f"pg_dump produced only {size} bytes; nothing written to the DB.\n{err}")


def apply():
    from pipeline.db import connect
    updates, undo, pages = _plan()
    if not updates:
        return
    if input(f"Apply {len(updates)} updates to prod? Type yes: ").strip() != "yes":
        sys.exit("Aborted.")
    load_dir = os.path.join(LOADS, datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    os.makedirs(load_dir)
    _backup(os.path.join(load_dir, "backup.sql.gz"))
    applied, skipped = [], []
    applied_path = os.path.join(load_dir, "applied_slugs.txt")
    conn = connect()
    try:
        with conn.cursor() as cur:
            for u, before in zip(updates, undo):
                cur.execute(FOCUS_SQL, (u[3],))
                focus = cur.fetchone()
                if focus:   # undo restores the focus the row has now, not the inventory's
                    before["old_focus_x"], before["old_focus_y"] = focus
                cur.execute(UPDATE_SQL, u)
                if cur.rowcount == 1:
                    applied.append(u[3])
                else:
                    skipped.append({"slug": u[3], "new_url": u[0], "expected_old_url": u[4] or ""})
        # Every record goes to disk before the commit, so a crash after it can still be undone.
        write_csv(os.path.join(load_dir, "UNDO.csv"), undo, UNDO_FIELDS)
        write_csv(os.path.join(load_dir, "skipped.csv"), skipped, ["slug", "new_url", "expected_old_url"])
        write_csv(os.path.join(load_dir, "sources.csv"),
                  [{"image_url": u[0], "source_page": pages[(u[3], u[0])]} for u in updates if u[3] in applied],
                  ["image_url", "source_page"])
        with open(applied_path + ".pending", "w", encoding="utf-8") as f:
            f.write("\n".join(applied) + ("\n" if applied else ""))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    os.replace(applied_path + ".pending", applied_path)
    print(f"Applied {len(applied)}, skipped {len(skipped)} (photo changed since it was proposed). Load: {load_dir}")
    print("Next: python -m pipeline.run (catalog), then python photo_thumbs.py --prune, "
          "then commit frontend/public/photos/")


def undo(load_dir, only=None):
    from pipeline.db import connect
    applied_path = os.path.join(load_dir, "applied_slugs.txt")
    if not os.path.exists(applied_path):   # apply died around its commit; UNDO_SQL's guard sorts it out
        applied_path += ".pending"
    with open(applied_path, encoding="utf-8") as f:
        applied = {line.strip() for line in f if line.strip()}
    if only:
        if only - applied:
            sys.exit(f"Not in this load: {', '.join(sorted(only - applied))}")
        applied = only
    rows = undo_rows(read_csv(os.path.join(load_dir, "UNDO.csv")), applied)
    if not rows:
        sys.exit("Nothing to revert.")
    if input(f"Revert {len(rows)} rows? Type yes: ").strip() != "yes":
        sys.exit("Aborted.")
    conn = connect()
    reverted = []
    try:
        with conn.cursor() as cur:
            for r in rows:
                cur.execute(UNDO_SQL, undo_params(r))
                if cur.rowcount == 1:
                    reverted.append(r["slug"])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    with open(os.path.join(load_dir, "undone_slugs.txt"), "a", encoding="utf-8") as f:
        f.writelines(slug + "\n" for slug in reverted)
    print(f"Reverted {len(reverted)} of {len(rows)} rows (rows changed since the load are left alone).")
    print("The reverted photos won't be proposed again; a different photo for the same person can be.")
    print("Next: python -m pipeline.run (catalog), then python photo_thumbs.py --refresh, "
          "then commit frontend/public/photos/")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="plan", choices=["prepare", "plan", "apply", "undo"])
    ap.add_argument("load_dir", nargs="?")
    ap.add_argument("--only", help="undo: comma-separated slugs to revert, instead of the whole load")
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
        undo(a.load_dir, set(a.only.split(",")) if a.only else None)


if __name__ == "__main__":
    main()
