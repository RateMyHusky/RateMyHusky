"""Merge each RateMyProfessors duplicate page into its Banner page, one transaction.

backend/data/professor_merges.csv names loser/survivor pairs: one professor filed
twice, once from RMP and once from Banner. For every pair this moves what hangs off
the loser's slug onto the survivor, then deletes the loser's page. Rows in the CSV
with no loser (teaching not shown) have nothing to merge and are skipped.

Order inside one pair is forced:

  1. rmp_links, survey_ratings, bookmarks, page_views, survey_pending_professors
                        moved first, because the loser's slug is how they are found.
  2. survey_ratings     a rater who rated the same course on both pages keeps only
                        the newer rating; the older is deleted BEFORE the move, or
                        the one-per-device / one-per-account unique indexes reject it.
  3. professor_aliases  the loser's aliases move (those the survivor already has are
                        dropped), then the old name and its words are added to the
                        survivor as approved 'merge' aliases (ON CONFLICT DO NOTHING, so a
                        rejected alias stays rejected).
  4. photo              copied to the survivor only if it has none; its previous photo
                        values are logged. A survivor in RENAMES gets that display name, and one in
                        SURVIVOR_DEPARTMENTS that department and its get_college college
                        (previous values logged), in professors and professors_catalog.
  5. reddit_mentions, reddit_sentiment, evidence   moved; a comment or Ask corpus row the
                        survivor already has is dropped, so nothing shows twice and the
                        weekly corpus rebuild finds no stale rows to prune.
  6. rmp_reviews        filed under the old name or the loser's stored name_key, re-keyed
                        to the survivor's name_key.
  7. Banner teaching    only a loser whose teaching is all spelled as a BANNER_ALIASES key for
                        the survivor (a name change: Banner still lists the old name). Its
                        banner_course_instructors and professor_teaching rows move to the
                        survivor with match_method 'banner_alias'. A term the survivor already
                        has in professor_teaching gets the loser's courses, term codes and
                        campuses folded into its row; a course the survivor already has in
                        banner_course_instructors keeps the survivor's row, and the loser's is
                        dropped (the next Banner refresh rebuilds both tables from sections).
  8. delete the loser   last, so a failure anywhere leaves the page standing.

Before any write, a department report lists pairs whose departments differ (printed in
dry-run and real runs; it is not logged).

Everything runs in one transaction after a precheck that refuses the whole batch if
any pair is already merged, has no survivor, has a survivor_key that is not the
survivor's stored name_key, or has Banner teaching on the loser that is not spelled as a
BANNER_ALIASES key for the survivor (the pair is the wrong way round). Every row moved, deleted or inserted is logged; the log is written and
flushed before the commit, so a merge never commits without its undo record. An Ask
corpus row dropped as a duplicate loses its embedding (ON DELETE CASCADE); the weekly
embed step recreates it if the row is restored.

Run with --dry-run first. It executes the same statements, reports the real counts,
and rolls back.

    python merge_professors.py --dry-run
    python merge_professors.py --log merge_log.json

--only LOSER_SLUG (repeatable) runs just those pairs, for run, --dry-run and --sweep (which
has no dry run of its own, so --sweep --dry-run is refused). Pairs
already merged and not named do not block the run; a slug that is not a loser in the CSV is
an error. Use it to add a pair after a batch has already been merged.

    python merge_professors.py --dry-run --only rachel-villari

A rating, bookmark or view whose request checked the loser's page before the merge
committed can still land on the old slug. A few minutes after the merge, --sweep moves
any such rows (for pairs already merged) onto the survivor:

    python merge_professors.py --sweep --log merge_sweep.json

Run order, for a pair whose loser had Banner teaching (a name change such as
rachel-villari -> rachel-larsen). The scheduled Banner and RMP refreshes run dev's code; the
backend serves main. The CSV row (redirect in professor_full._resolve_professor, rating
fallback in ratings.live_professor_slug) and the BANNER_ALIASES entry
(scraper/match_banner_instructors.py, the old spelling -> survivor_key) both ship in the PR.

  1. Merge the PR to dev first, so the weekly matcher has the alias before the loser's page
     is gone. Otherwise a Banner refresh plus pipeline.run recreates the loser's page.
  2. Release dev to main, or knowingly accept that /professor/<loser> 404s and old rate
     links are refused until it does.
  3. Check `gh run list`: no scheduled refresh running, and stay clear of the Sun 10:00 and
     Mon 08:00 UTC windows. A refresh that reads the index before the merge commits can
     write a ghost row.
  4. python merge_professors.py --dry-run --only rachel-villari
  5. python merge_professors.py --only rachel-villari --log merge_log_larsen.json
  6. A few minutes later:
     python merge_professors.py --sweep --only rachel-villari --log merge_sweep_larsen.json
  7. python -m pipeline.run --dry-run, then the real pipeline.run right away. It rebuilds
     professors_catalog and source_summary; until it runs, the survivor shows no ratings
     and no photo.
  8. Redeploy the frontend so the sitemap drops the old slug.
"""

import argparse
import errno
import json
import os
import sys
from datetime import datetime

import psycopg2.extras

import load_rmp
from pipeline.names import get_college, search_fold
from prof_aliases import ALIAS_MAP, _normalize_name, load_merges

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scraper"))
from match_banner_instructors import BANNER_ALIASES  # noqa: E402

# Survivors whose stored display name is wrong. Banner truncates long names; the
# faculty page has the full one.
RENAMES = {"melissa-wolter-gustaf": "Melissa Wolter-Gustafson"}

# Survivors whose stored department is the wrong one. rachel-larsen was created from Banner
# with Psychology; she teaches co-op professional development and her CAMD faculty page
# (and rachel-villari's page) say Visual Arts. The college is derived from the department
# with get_college, as pipeline.roster.recollege does, so the pipeline keeps it.
SURVIVOR_DEPARTMENTS = {"rachel-larsen": "Visual Arts"}


def precheck(cur, pairs):
    """Problems that must stop the batch; an empty list means go."""
    problems = []
    for pair in pairs:
        loser, survivor = pair["loser_slug"], pair["survivor_slug"]
        if not loser:
            continue
        cur.execute("SELECT slug, name_key FROM professors WHERE slug = ANY(%s)", ([loser, survivor],))
        present = {r["slug"]: r["name_key"] for r in cur.fetchall()}
        if loser not in present:
            problems.append(f"{loser}: already merged")
        if survivor not in present:
            problems.append(f"{survivor}: survivor not found")
        elif present[survivor] != pair["survivor_key"]:
            # The RMP manual link and the review re-key both write survivor_key.
            problems.append(f"{survivor}: survivor_key '{pair['survivor_key']}' "
                            f"is not its name_key '{present[survivor]}'")
        if _unmapped_teaching_keys(cur, loser, pair):
            problems.append(f"{loser}: Banner teaching attaches to the loser; pair is the wrong way round")
    return problems


def _unmapped_teaching_keys(cur, loser, pair):
    """Banner spellings on the loser's teaching that would not rematch to the survivor once
    the loser is gone. match_one tries the exact name_key, then ALIAS_MAP, then
    BANNER_ALIASES, so a key passes only if BANNER_ALIASES sends it to the survivor, ALIAS_MAP
    has no entry for it, and no other live professor has it as a name_key. An ALIAS_MAP entry
    fails even when it names the survivor: that match must pass the matcher's subject check,
    which a BANNER_ALIASES match skips, so the next refresh could unlink the moved teaching."""
    keys = _loser_teaching_keys(cur, loser)
    if not keys:
        return set()
    cur.execute("SELECT name_key FROM professors WHERE name_key = ANY(%s) AND slug <> %s",
                (sorted(keys), loser))
    taken = {r["name_key"] for r in cur.fetchall()}
    return {k for k in keys
            if BANNER_ALIASES.get(k) != pair["survivor_key"]
            or k in ALIAS_MAP
            or k in taken}


def _loser_teaching_keys(cur, loser):
    """Every Banner spelling on the loser's teaching rows: professor_teaching.name_key,
    banner_course_instructors.instructor_key and each key merged into its instructor_keys."""
    cur.execute("SELECT name_key AS k FROM professor_teaching WHERE professor_slug = %s "
                "UNION ALL SELECT instructor_key FROM banner_course_instructors WHERE professor_slug = %s "
                "UNION ALL SELECT unnest(string_to_array(instructor_keys, '|')) "
                "FROM banner_course_instructors WHERE professor_slug = %s", (loser, loser, loser))
    return {r["k"] for r in cur.fetchall()}


def select_pairs(pairs, only):
    """The pairs named by --only (loser slugs); all of them when only is empty."""
    only = set(only or ())
    unknown = only - {p["loser_slug"] for p in pairs if p["loser_slug"]}
    if unknown:
        raise ValueError(f"--only: not a loser in the merge list: {', '.join(sorted(unknown))}")
    return [p for p in pairs if p["loser_slug"] in only] if only else pairs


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


def _union(column, sep):
    """SQL for the sorted, de-duplicated union of s.<column> and l.<column>, both
    sep-joined lists, joined with sep again (build_rows' format)."""
    return (f"array_to_string(ARRAY(SELECT DISTINCT x COLLATE \"C\" FROM unnest(string_to_array(s.{column}, "
            f"'{sep}') || string_to_array(l.{column}, '{sep}')) x WHERE x <> '' ORDER BY 1), '{sep}')")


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


def _move_user_rows(cur, log, pair):
    """Rows the site writes against a professor's slug. Also run by sweep(), for rows a
    request wrote to the loser after the merge committed."""
    loser, survivor = pair["loser_slug"], pair["survivor_slug"]
    args = (survivor, loser)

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

    _move(cur, log, pair, "survey_pending_professors",
          "UPDATE survey_pending_professors SET resolved_slug = %s WHERE resolved_slug = %s RETURNING id",
          args)


def merge_pair(cur, pair, log, skipped):
    loser, survivor = pair["loser_slug"], pair["survivor_slug"]
    args = (survivor, loser)
    cur.execute("SELECT name_key FROM professors WHERE slug = %s", (loser,))
    loser_key = cur.fetchone()["name_key"]

    _move(cur, log, pair, "rmp_links",
          "UPDATE rmp_links SET slug = %s WHERE slug = %s RETURNING rmp_id", args)
    _move_user_rows(cur, log, pair)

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
    if survivor in RENAMES:
        for table in ("professors", "professors_catalog"):
            _move(cur, log, pair, table,
                  f"UPDATE {table} s SET name = %s FROM {table} o WHERE s.slug = %s AND o.slug = s.slug "
                  "AND s.name <> %s RETURNING s.slug, o.name AS old_name",
                  (RENAMES[survivor], survivor, RENAMES[survivor]))
    if survivor in SURVIVOR_DEPARTMENTS:
        department = SURVIVOR_DEPARTMENTS[survivor]
        for table in ("professors", "professors_catalog"):
            _move(cur, log, pair, table,
                  f"UPDATE {table} s SET department = %s, college = %s FROM {table} o "
                  "WHERE s.slug = %s AND o.slug = s.slug "
                  "AND (s.department, s.college) IS DISTINCT FROM (%s, %s) "
                  "RETURNING s.slug, o.department AS old_department, o.college AS old_college",
                  (department, get_college(department), survivor, department, get_college(department)))

    # A comment matched to both pages keeps the survivor's mention, or it would show twice.
    _delete(cur, log, pair, "reddit_mentions",
            "DELETE FROM reddit_mentions l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 FROM "
            "reddit_mentions s WHERE s.professor_slug = %s AND s.source_type = l.source_type "
            "AND s.source_id = l.source_id) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "reddit_mentions",
          "UPDATE reddit_mentions SET professor_slug = %s WHERE professor_slug = %s RETURNING mention_id", args)
    _delete(cur, log, pair, "reddit_sentiment",
            "DELETE FROM reddit_sentiment l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 FROM "
            "reddit_sentiment s WHERE s.professor_slug = %s AND s.source_type = l.source_type "
            "AND s.source_id = l.source_id) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "reddit_sentiment",
          "UPDATE reddit_sentiment SET professor_slug = %s WHERE professor_slug = %s "
          "RETURNING source_type, source_id, professor_slug", args)

    # The Ask corpus keys rows on the slug too: moved, they keep their ids and embeddings,
    # and the weekly rebuild sees them as current instead of pruning them as stale.
    _delete(cur, log, pair, "evidence",
            "DELETE FROM evidence l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 FROM evidence s "
            "WHERE s.professor_slug = %s AND s.source = l.source AND s.source_ref = l.source_ref "
            "AND s.course_code IS NOT DISTINCT FROM l.course_code) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "evidence",
          "UPDATE evidence SET professor_slug = %s WHERE professor_slug = %s RETURNING id", args)

    # The pipeline re-keys only reviews on linked pages; one already keyed to the loser's
    # name but on no linked page would end up on no page once the loser is deleted.
    _move(cur, log, pair, "rmp_reviews",
          "UPDATE rmp_reviews SET name_key = %s WHERE name_key = ANY(%s) RETURNING id",
          (pair["survivor_key"], [_normalize_name(pair["old_name"]), loser_key]))

    # Teaching spelled as the survivor's old name (precheck allows nothing else): the page it
    # showed on is going, so it follows. instructor_key stays as Banner spells it, which is
    # what the weekly matcher keys on. A course the survivor already has keeps the survivor's
    # row: two rows for one course would list it twice on the survivor's page and the course
    # page, and the stats can't be combined without the sections. The next Banner refresh
    # merges them. Until then the survivor's row takes the loser's spellings into
    # instructor_keys, as that refresh would, so sections Banner files under them (matched
    # on instructor_keys by term_taught, the course-section view and the roster checks)
    # still find a row.
    _move(cur, log, pair, "banner_course_instructors",
          "UPDATE banner_course_instructors s SET instructor_keys = array_to_string(ARRAY(SELECT DISTINCT "
          "x COLLATE \"C\" FROM unnest(string_to_array(coalesce(s.instructor_keys, s.instructor_key), '|') "
          "|| string_to_array(l.keys, '|')) x WHERE x <> '' ORDER BY 1), '|') "
          "FROM (SELECT subject_course, string_agg(coalesce(instructor_keys, instructor_key), '|') AS keys "
          "FROM banner_course_instructors WHERE professor_slug = %s GROUP BY subject_course) l, "
          "banner_course_instructors o "
          "WHERE s.professor_slug = %s AND s.subject_course = l.subject_course "
          "AND o.subject_course = s.subject_course AND o.instructor_key = s.instructor_key "
          "RETURNING s.subject_course, s.instructor_key, o.instructor_keys AS old_instructor_keys",
          (loser, survivor))
    _delete(cur, log, pair, "banner_course_instructors",
            "DELETE FROM banner_course_instructors l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 "
            "FROM banner_course_instructors s WHERE s.professor_slug = %s "
            "AND s.subject_course = l.subject_course) RETURNING l.*", (loser, survivor))
    _move(cur, log, pair, "banner_course_instructors",
          "UPDATE banner_course_instructors b SET professor_slug = %s, name_key = %s, "
          "match_method = 'banner_alias' FROM banner_course_instructors o "
          "WHERE b.professor_slug = %s AND o.subject_course = b.subject_course "
          "AND o.instructor_key = b.instructor_key "
          "RETURNING b.subject_course, b.instructor_key, o.professor_slug AS old_professor_slug, "
          "o.name_key AS old_name_key, o.match_method AS old_match_method",
          (survivor, pair["survivor_key"], loser))
    # A term both have: the loser's courses, term codes and campuses join the survivor's row,
    # as build_rows joins two spellings of one professor; then the loser's row is dropped.
    _move(cur, log, pair, "professor_teaching",
          f"UPDATE professor_teaching s SET term_codes = {_union('term_codes', ',')}, "
          f"course_codes = {_union('course_codes', ',')}, campuses = {_union('campuses', '|')} "
          "FROM (SELECT term_desc, string_agg(term_codes, ',') AS term_codes, "
          "string_agg(course_codes, ',') AS course_codes, string_agg(campuses, '|') AS campuses "
          "FROM professor_teaching WHERE professor_slug = %s GROUP BY term_desc) l, professor_teaching o "
          "WHERE s.name_key = %s AND s.term_desc = l.term_desc "
          "AND o.name_key = s.name_key AND o.term_desc = s.term_desc "
          "RETURNING s.name_key, s.term_desc, o.term_codes AS old_term_codes, "
          "o.course_codes AS old_course_codes, o.campuses AS old_campuses",
          (loser, pair["survivor_key"]))
    _delete(cur, log, pair, "professor_teaching",
            "DELETE FROM professor_teaching l WHERE l.professor_slug = %s AND EXISTS (SELECT 1 FROM "
            "professor_teaching s WHERE s.name_key = %s AND s.term_desc = l.term_desc) RETURNING l.*",
            (loser, pair["survivor_key"]))
    _move(cur, log, pair, "professor_teaching",
          "UPDATE professor_teaching t SET professor_slug = %s, name_key = %s, "
          "match_method = 'banner_alias' FROM professor_teaching o "
          "WHERE t.professor_slug = %s AND o.name_key = t.name_key AND o.term_desc = t.term_desc "
          "RETURNING t.term_desc, o.name_key AS old_name_key, t.name_key AS new_name_key, "
          "o.professor_slug AS old_professor_slug, o.match_method AS old_match_method",
          (survivor, pair["survivor_key"], loser))

    _delete(cur, log, pair, "professors", "DELETE FROM professors WHERE slug = %s RETURNING *", (loser,))
    _delete(cur, log, pair, "professors_catalog",
            "DELETE FROM professors_catalog WHERE slug = %s RETURNING *", (loser,))


def _tally(entries):
    counts = {}
    for e in entries:
        key = f"{e['table']}.{e['action']}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def run(conn, pairs, dry_run=False, log_path=None, only=()):
    pairs = [p for p in select_pairs(pairs, only) if p["loser_slug"]]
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
    _commit_with_log(conn, log, log_path)
    return {"ok": True, "counts": counts}


def _commit_with_log(conn, log, log_path):
    """Write and flush the undo log to <log_path>.pending, commit, then rename it into place.
    The log is the only undo record, so a log that cannot be written stops the commit; an
    existing file (log or .pending) is never overwritten."""
    if not log_path:
        conn.commit()
        return
    pending = f"{log_path}.pending"
    try:
        if os.path.exists(log_path):
            raise FileExistsError(errno.EEXIST, "log file exists", str(log_path))
        payload = json.dumps(log, default=str, indent=1)
        with open(pending, "x", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        conn.rollback()
        raise
    conn.commit()
    os.replace(pending, log_path)
    print(f"Log written to {log_path}")


def sweep(conn, pairs, log_path=None, only=()):
    """For pairs already merged, move ratings, bookmarks, views, aliases and pending
    professors that requests wrote to the loser's slug after the merge committed."""
    log = []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        try:
            for pair in (p for p in select_pairs(pairs, only) if p["loser_slug"]):
                cur.execute("SELECT slug FROM professors WHERE slug = ANY(%s)",
                            ([pair["loser_slug"], pair["survivor_slug"]],))
                present = {r["slug"] for r in cur.fetchall()}
                if pair["loser_slug"] in present or pair["survivor_slug"] not in present:
                    continue
                start = len(log)
                _move_user_rows(cur, log, pair)
                if len(log) > start:
                    print(f"{pair['loser_slug']} -> {pair['survivor_slug']}: {_tally(log[start:])}")
        except Exception:
            conn.rollback()
            raise
    counts = _tally(log)
    print(f"Sweep: {counts or 'nothing left on merged slugs'}")
    _commit_with_log(conn, log, log_path if log else None)
    return {"ok": True, "counts": counts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="run everything, then roll back")
    parser.add_argument("--sweep", action="store_true",
                        help="after the merge: move rows written to merged slugs since it committed")
    parser.add_argument("--only", action="append", default=[], metavar="LOSER_SLUG",
                        help="run just this loser's pair; repeatable (also for --dry-run and --sweep)")
    parser.add_argument("--log", default=f"merge_log_{datetime.now():%Y%m%d_%H%M%S}.json")
    args = parser.parse_args(argv)
    if args.sweep and args.dry_run:
        parser.error("--sweep has no dry run: it commits what it moves")
    pairs = load_merges()
    try:
        select_pairs(pairs, args.only)
    except ValueError as e:
        parser.error(str(e))
    conn = load_rmp.get_connection()
    try:
        if args.sweep:
            result = sweep(conn, pairs, log_path=args.log, only=args.only)
        else:
            result = run(conn, pairs, dry_run=args.dry_run, log_path=args.log, only=args.only)
    finally:
        conn.close()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
