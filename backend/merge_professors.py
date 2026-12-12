"""Merge each RateMyProfessors duplicate page into its Banner page, one transaction.

backend/data/professor_merges.csv names 176 loser/survivor pairs: one professor filed
twice, once from RMP and once from Banner. For every pair this moves what hangs off
the loser's slug onto the survivor, then deletes the loser's page. Rows in the CSV
with no loser (teaching not shown) have nothing to merge and are skipped.

Order inside one pair is forced:

  1. rmp_links, survey_ratings, bookmarks, page_views   moved first, because the
                        loser's slug is how they are found.
  2. survey_ratings     a rater who rated the same course on both pages keeps only
                        the newer rating; the older is deleted BEFORE the move, or
                        the one-per-device / one-per-account unique indexes reject it.
  3. delete the loser   last, so a failure anywhere leaves the page standing.

Everything runs in one transaction after a precheck that refuses the whole batch if
any pair is already merged, has no survivor, or has Banner teaching on the loser
(the pair is the wrong way round). Every row moved, deleted or inserted is logged;
the log is written only after the commit.

Run with --dry-run first. It executes the same statements, reports the real counts,
and rolls back.

    python merge_professors.py --dry-run
    python merge_professors.py --log merge_log.json
"""

import argparse
import contextlib
import json
import sys
from datetime import datetime

import psycopg2.extras

import load_rmp
from prof_aliases import load_merges


def precheck(cur, pairs):
    """Problems that must stop the batch; an empty list means go."""
    problems = []
    for pair in pairs:
        loser, survivor = pair["loser_slug"], pair["survivor_slug"]
        if not loser:
            continue
        cur.execute("SELECT slug FROM professors WHERE slug = ANY(%s)", ([loser, survivor],))
        present = {r["slug"] for r in cur.fetchall()}
        if loser not in present:
            problems.append(f"{loser}: already merged")
        if survivor not in present:
            problems.append(f"{survivor}: survivor not found")
        cur.execute("SELECT 1 FROM professor_teaching WHERE professor_slug = %s "
                    "UNION ALL SELECT 1 FROM banner_course_instructors WHERE professor_slug = %s LIMIT 1",
                    (loser, loser))
        if cur.fetchone():
            problems.append(f"{loser}: Banner teaching attaches to the loser; pair is the wrong way round")
    return problems


def _log(log, pair, table, action, row):
    log.append({"pair": pair["loser_slug"], "table": table, "action": action, "row": row})


def _move(cur, log, pair, table, sql, params):
    """Run an UPDATE ... RETURNING <key> and log each moved row's key."""
    cur.execute(sql, params)
    for row in cur.fetchall():
        _log(log, pair, table, "update", dict(row))


def _delete(cur, log, pair, table, sql, params):
    """Run a DELETE ... RETURNING * and log each full deleted row."""
    cur.execute(sql, params)
    for row in cur.fetchall():
        _log(log, pair, table, "delete", dict(row))


def merge_pair(cur, pair, log):
    loser, survivor = pair["loser_slug"], pair["survivor_slug"]
    args = (survivor, loser)

    _move(cur, log, pair, "rmp_links",
          "UPDATE rmp_links SET slug = %s WHERE slug = %s RETURNING rmp_id", args)

    # Same rater, same course on both pages: delete the older (review_ratings.move_ratings
    # rule, slug to slug), then move the rest.
    _delete(cur, log, pair, "survey_ratings",
            "DELETE FROM survey_ratings d USING survey_ratings o "
            "WHERE d.id <> o.id AND (d.account_hash = o.account_hash "
            "OR (d.account_hash IS NULL AND o.account_hash IS NULL AND d.device_hash = o.device_hash)) "
            "AND d.pending_professor_id IS NOT DISTINCT FROM o.pending_professor_id "
            "AND d.course_code IS NOT DISTINCT FROM o.course_code "
            "AND d.pending_course_id IS NOT DISTINCT FROM o.pending_course_id "
            "AND ((d.professor_slug = %s AND o.professor_slug = %s) "
            "OR (d.professor_slug = %s AND o.professor_slug = %s)) "
            "AND (d.updated_at, d.id) < (o.updated_at, o.id) RETURNING d.*",
            (loser, survivor, survivor, loser))
    _move(cur, log, pair, "survey_ratings",
          "UPDATE survey_ratings SET professor_slug = %s WHERE professor_slug = %s RETURNING id", args)

    _delete(cur, log, pair, "bookmarks",
            "DELETE FROM bookmarks l WHERE l.item_type = 'professor' AND l.item_key = %s "
            "AND EXISTS (SELECT 1 FROM bookmarks s WHERE s.user_sub = l.user_sub "
            "AND s.item_type = 'professor' AND s.item_key = %s) RETURNING l.*",
            (loser, survivor))
    _move(cur, log, pair, "bookmarks",
          "UPDATE bookmarks SET item_key = %s WHERE item_type = 'professor' AND item_key = %s RETURNING id",
          args)

    _move(cur, log, pair, "page_views",
          "UPDATE page_views SET item_key = %s WHERE item_type = 'professor' AND item_key = %s RETURNING id",
          args)

    _delete(cur, log, pair, "professors", "DELETE FROM professors WHERE slug = %s RETURNING *", (loser,))
    _delete(cur, log, pair, "professors_catalog",
            "DELETE FROM professors_catalog WHERE slug = %s RETURNING *", (loser,))


def _tally(entries):
    counts = {}
    for e in entries:
        key = f"{e['table']}.{e['action']}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def run(conn, pairs, dry_run=False, log_path=None):
    pairs = [p for p in pairs if p["loser_slug"]]
    log = []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        problems = precheck(cur, pairs)
        if problems:
            conn.rollback()
            print("Precheck failed, nothing written:")
            for p in problems:
                print(f"  {p}")
            return {"ok": False, "problems": problems}
        try:
            for pair in pairs:
                start = len(log)
                merge_pair(cur, pair, log)
                print(f"{pair['loser_slug']} -> {pair['survivor_slug']}: {_tally(log[start:])}")
        except Exception:
            conn.rollback()
            raise
    counts = _tally(log)
    print(f"Total ({len(pairs)} pairs): {counts}")
    if dry_run:
        conn.rollback()
        print("Dry run: rolled back.")
        return {"ok": True, "counts": counts}
    # Open the log before committing: the log is the only undo record, so a path that
    # cannot be written must stop the merge rather than follow a commit.
    try:
        f = open(log_path, "w", encoding="utf-8") if log_path else None
    except OSError:
        conn.rollback()
        raise
    with contextlib.nullcontext() if f is None else f:
        conn.commit()
        if f:
            json.dump(log, f, default=str, indent=1)
            print(f"Log written to {log_path}")
    return {"ok": True, "counts": counts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="run everything, then roll back")
    parser.add_argument("--log", default=f"merge_log_{datetime.now():%Y%m%d_%H%M%S}.json")
    args = parser.parse_args(argv)
    conn = load_rmp.get_connection()
    try:
        result = run(conn, load_merges(), dry_run=args.dry_run, log_path=args.log)
    finally:
        conn.close()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
