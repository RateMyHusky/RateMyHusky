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
  3. professor_aliases  the loser's aliases move (those the survivor already has are
                        dropped), then the old name and its words are added to the
                        survivor as approved 'merge' aliases (ON CONFLICT DO NOTHING, so a
                        rejected alias stays rejected).
  4. photo              copied to the survivor only if it has none; its previous photo
                        values are logged.
  5. reddit_mentions, reddit_sentiment   moved; sentiment the survivor already has is dropped.
  6. rmp_reviews        filed under the old name, re-keyed to the survivor's name_key.
  7. delete the loser   last, so a failure anywhere leaves the page standing.

Before any write, a department report lists pairs whose departments differ (printed in
dry-run and real runs; it is not logged).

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
from pipeline.names import search_fold
from prof_aliases import _normalize_name, load_merges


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


def _insert(cur, log, pair, table, sql, params):
    """Run an INSERT ... ON CONFLICT DO NOTHING RETURNING * and log only rows inserted."""
    cur.execute(sql, params)
    for row in cur.fetchall():
        _log(log, pair, table, "insert", dict(row))


def _words(text):
    return [w for w in (search_fold(t) for t in text.split()) if w]


def department_report(cur, pairs):
    """(loser_slug, loser_dept, survivor_slug, survivor_dept) for pairs whose departments differ."""
    report = []
    for pair in pairs:
        loser, survivor = pair["loser_slug"], pair["survivor_slug"]
        if not loser:
            continue
        cur.execute("SELECT slug, department FROM professors WHERE slug = ANY(%s)", ([loser, survivor],))
        dept = {r["slug"]: r["department"] for r in cur.fetchall()}
        if dept.get(loser) != dept.get(survivor):
            report.append((loser, dept.get(loser), survivor, dept.get(survivor)))
    return report


def merge_pair(cur, pair, log, skipped):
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

    _delete(cur, log, pair, "professor_aliases",
            "DELETE FROM professor_aliases l WHERE l.slug = %s AND EXISTS (SELECT 1 FROM professor_aliases s "
            "WHERE s.slug = %s AND s.alias_key = l.alias_key) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "professor_aliases",
          "UPDATE professor_aliases SET slug = %s WHERE slug = %s RETURNING id", args)

    cur.execute("SELECT name FROM professors WHERE slug = %s", (survivor,))
    survivor_words = set(_words(cur.fetchone()["name"]))
    old_words = _words(pair["old_name"])
    keys = [" ".join(old_words)] + [w for w in old_words if len(w) > 1 and w not in survivor_words]
    for key in dict.fromkeys(keys):
        # created_at < now() counts only aliases approved before this run: now() is the
        # transaction start, so aliases inserted by earlier pairs here do not block this one.
        cur.execute("SELECT slug FROM professor_aliases WHERE alias_key = %s AND status = 'approved' "
                    "AND slug <> %s AND created_at < now() LIMIT 1", (key, survivor))
        other = cur.fetchone()
        if other:
            if key != keys[0]:
                skipped.append((loser, key, other["slug"]))
            continue
        _insert(cur, log, pair, "professor_aliases",
                "INSERT INTO professor_aliases (alias_key, slug, source, status) "
                "VALUES (%s, %s, 'merge', 'approved') "
                "ON CONFLICT (alias_key, slug) DO NOTHING RETURNING *", (key, survivor))

    # Logs the survivor's pre-update photo values too (o is its snapshot row), so undo can restore them.
    _move(cur, log, pair, "professors",
          "UPDATE professors s SET image_url = l.image_url, focus_x = l.focus_x, focus_y = l.focus_y "
          "FROM professors l, professors o WHERE s.slug = %s AND o.slug = s.slug AND l.slug = %s "
          "AND COALESCE(s.image_url, '') = '' AND COALESCE(l.image_url, '') <> '' "
          "RETURNING s.slug, o.image_url AS old_image_url, o.focus_x AS old_focus_x, "
          "o.focus_y AS old_focus_y", args)

    _move(cur, log, pair, "reddit_mentions",
          "UPDATE reddit_mentions SET professor_slug = %s WHERE professor_slug = %s RETURNING mention_id", args)
    _delete(cur, log, pair, "reddit_sentiment",
            "DELETE FROM reddit_sentiment l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 FROM "
            "reddit_sentiment s WHERE s.professor_slug = %s AND s.source_type = l.source_type "
            "AND s.source_id = l.source_id) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "reddit_sentiment",
          "UPDATE reddit_sentiment SET professor_slug = %s WHERE professor_slug = %s "
          "RETURNING source_type, source_id, professor_slug", args)

    # The pipeline re-keys only reviews on linked pages; one already keyed to the loser's
    # name but on no linked page would end up on no page once the loser is deleted.
    _move(cur, log, pair, "rmp_reviews",
          "UPDATE rmp_reviews SET name_key = %s WHERE name_key = %s RETURNING id",
          (pair["survivor_key"], _normalize_name(pair["old_name"])))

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
    skipped = []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        problems = precheck(cur, pairs)
        if not problems:
            for loser, loser_dept, survivor, survivor_dept in department_report(cur, pairs):
                print(f"Department differs: {loser} ({loser_dept}) -> {survivor} ({survivor_dept})")
        if problems:
            conn.rollback()
            print("Precheck failed, nothing written:")
            for p in problems:
                print(f"  {p}")
            return {"ok": False, "problems": problems}
        try:
            for pair in pairs:
                start = len(log)
                merge_pair(cur, pair, log, skipped)
                print(f"{pair['loser_slug']} -> {pair['survivor_slug']}: {_tally(log[start:])}")
        except Exception:
            conn.rollback()
            raise
    for e in log:
        if e["table"] == "survey_ratings" and e["action"] == "delete":
            r = e["row"]
            rater = f"account {r['account_hash'][:12]}" if r["account_hash"] else f"device {r['device_hash'][:12]}"
            print(f"Rating collision: deleted {r['id']} ({e['pair']}), {rater}, "
                  f"course {r['course_code']}, updated {r['updated_at']}")
    for loser, word, other in skipped:
        print(f"Word alias skipped: {loser} '{word}' already approved for {other}")
    counts = _tally(log)
    print(f"Total ({len(pairs)} pairs): {counts}")
    if dry_run:
        conn.rollback()
        print("Dry run: rolled back.")
        return {"ok": True, "counts": counts}
    # Open the log before committing: the log is the only undo record, so a path that
    # cannot be written must stop the merge rather than follow a commit.
    try:
        f = open(log_path, "x", encoding="utf-8") if log_path else None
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
