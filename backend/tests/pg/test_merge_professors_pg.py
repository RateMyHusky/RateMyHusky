"""merge_professors against the real schema: moves, collisions, dry run, precheck."""

import json
import pathlib
import sys
import uuid

import psycopg2.extras
import pytest

import merge_professors
from tests.pg.pgutil import query_fn, rows, truncate

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "scraper"))
import load_evidence  # noqa: E402

LOSER, SURVIVOR = "larry-ginsberg", "laurance-ginsberg"
PAIR = {"loser_slug": LOSER, "survivor_slug": SURVIVOR, "survivor_key": "laurance ginsberg",
        "banner_key": "laurance ginsberg", "old_name": "Larry Ginsberg", "evidence": "test"}
TABLES = ("professors", "professors_catalog", "professor_teaching", "rmp_links", "survey_ratings",
          "bookmarks", "page_views", "professor_aliases", "reddit_mentions", "reddit_sentiment",
          "banner_course_instructors", "rmp_reviews", "evidence", "reddit_text", "survey_pending_professors")


@pytest.fixture(autouse=True)
def seed(pg):
    truncate(pg, *TABLES)
    with pg.cursor() as cur:
        for slug, name, origin in ((LOSER, "Larry Ginsberg", "rmp"), (SURVIVOR, "Laurance Ginsberg", "banner")):
            cur.execute("INSERT INTO professors (slug, name, name_key, origin) VALUES (%s, %s, %s, %s)",
                        (slug, name, name.lower(), origin))
            cur.execute("INSERT INTO professors_catalog (slug, name, name_key) VALUES (%s, %s, %s)",
                        (slug, name, name.lower()))
        cur.execute("INSERT INTO professor_teaching (professor_slug, name_key, term_desc, term_codes, "
                    "course_codes, match_method, scraped_at) "
                    "VALUES (%s, 'laurance ginsberg', 'Fall 2025', '202610', 'CS2500', 'exact', now())",
                    (SURVIVOR,))
        cur.execute("INSERT INTO rmp_links (rmp_id, rmp_name, professor_url, slug, match_method) "
                    "VALUES (1, 'Larry Ginsberg', 'https://rmp/1', %s, 'exact')", (LOSER,))
    pg.commit()


def insert(pg, slug, course, updated_at, device="d1", account=None):
    with pg.cursor() as cur:
        cur.execute(
            "INSERT INTO survey_ratings (id, professor_slug, course_code, rating, hours, status, "
            "device_hash, new_device, network_type, updated_at, account_hash) "
            "VALUES (%s, %s, %s, 4, '3-4', 'accepted', %s, true, 'unknown', %s, %s)",
            (str(uuid.uuid4()), slug, course, device, updated_at, account))
    pg.commit()


def bookmark(pg, user, slug):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO bookmarks (user_sub, item_type, item_key) VALUES (%s, 'professor', %s)",
                    (user, slug))
    pg.commit()


def view(pg, slug):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO page_views (viewer_hash, item_type, item_key, visible_seconds, "
                    "reached_section) VALUES ('v1', 'professor', %s, 5, false)", (slug,))
    pg.commit()


def snapshot(pg):
    return {t: rows(pg, f"SELECT * FROM {t} ORDER BY {t}.*::text") for t in TABLES}


def run(pg, pairs=(PAIR,), **kw):
    return merge_professors.run(pg, list(pairs), **kw)


def test_moves_link_ratings_bookmarks_views_and_deletes_loser(pg):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z")
    bookmark(pg, "u1", LOSER)
    view(pg, LOSER)
    assert run(pg)["ok"]
    assert rows(pg, "SELECT slug FROM rmp_links") == [{"slug": SURVIVOR}]
    assert rows(pg, "SELECT professor_slug FROM survey_ratings") == [{"professor_slug": SURVIVOR}]
    assert rows(pg, "SELECT item_key FROM bookmarks") == [{"item_key": SURVIVOR}]
    assert rows(pg, "SELECT item_key FROM page_views") == [{"item_key": SURVIVOR}]
    assert rows(pg, "SELECT slug FROM professors WHERE slug = %s", (LOSER,)) == []
    assert rows(pg, "SELECT slug FROM professors_catalog WHERE slug = %s", (LOSER,)) == []


def test_same_rater_same_course_keeps_the_newer(pg, tmp_path):
    insert(pg, LOSER, "CS2500", "2026-02-01T00:00:00Z")
    insert(pg, SURVIVOR, "CS2500", "2026-01-01T00:00:00Z")
    older = rows(pg, "SELECT * FROM survey_ratings WHERE professor_slug = %s", (SURVIVOR,))[0]
    newer_id = rows(pg, "SELECT id FROM survey_ratings WHERE professor_slug = %s", (LOSER,))[0]["id"]
    log_path = tmp_path / "log.json"
    assert run(pg, log_path=log_path)["ok"]
    left = rows(pg, "SELECT id, professor_slug FROM survey_ratings")
    assert left == [{"id": newer_id, "professor_slug": SURVIVOR}]
    deletes = [e for e in json.loads(log_path.read_text())
               if e["table"] == "survey_ratings" and e["action"] == "delete"]
    assert len(deletes) == 1 and deletes[0]["pair"] == LOSER
    assert deletes[0]["row"] == json.loads(json.dumps(older, default=str))


def test_same_rater_other_course_or_other_identity_keeps_both(pg):
    insert(pg, SURVIVOR, "CS2500", "2026-01-01T00:00:00Z")
    insert(pg, LOSER, "CS3500", "2026-01-01T00:00:00Z")
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z", device="d2")
    insert(pg, SURVIVOR, "CS2500", "2026-01-01T00:00:00Z", device="d2", account="a1")
    assert run(pg)["ok"]
    assert rows(pg, "SELECT count(*) AS n FROM survey_ratings WHERE professor_slug = %s", (SURVIVOR,)) == [{"n": 4}]


def test_bookmark_on_both_pages_keeps_one(pg):
    bookmark(pg, "u1", LOSER)
    bookmark(pg, "u1", SURVIVOR)
    bookmark(pg, "u2", LOSER)
    assert run(pg)["ok"]
    assert rows(pg, "SELECT user_sub, item_key FROM bookmarks ORDER BY user_sub") == [
        {"user_sub": "u1", "item_key": SURVIVOR}, {"user_sub": "u2", "item_key": SURVIVOR}]


def test_dry_run_writes_nothing(pg, tmp_path):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z")
    insert(pg, SURVIVOR, "CS2500", "2026-02-01T00:00:00Z")
    bookmark(pg, "u1", LOSER)
    view(pg, LOSER)
    before = snapshot(pg)
    log_path = tmp_path / "log.json"
    result = run(pg, dry_run=True, log_path=log_path)
    assert snapshot(pg) == before
    assert result["ok"] and result["counts"]["rmp_links.update"] == 1
    assert result["counts"]["professors.delete"] == 1
    assert not log_path.exists()


def test_failed_precheck_writes_nothing(pg):
    bad = dict(PAIR, loser_slug="nobody-here", survivor_slug="no-survivor")
    before = snapshot(pg)
    result = run(pg, pairs=(PAIR, bad))
    assert result["ok"] is False
    assert "no-survivor: survivor not found" in result["problems"]
    assert snapshot(pg) == before


def test_rerun_after_success_reports_already_merged(pg):
    assert run(pg)["ok"]
    after = snapshot(pg)
    result = run(pg)
    assert result["ok"] is False
    assert f"{LOSER}: already merged" in result["problems"]
    assert snapshot(pg) == after


def test_pairs_without_a_loser_are_skipped(pg):
    assert run(pg, pairs=(dict(PAIR, loser_slug=""), PAIR))["ok"]
    assert rows(pg, "SELECT slug FROM professors") == [{"slug": SURVIVOR}]


@pytest.mark.parametrize("table", ["professor_teaching", "banner_course_instructors"])
def test_banner_on_loser_aborts(pg, table):
    with pg.cursor() as cur:
        if table == "professor_teaching":
            cur.execute("INSERT INTO professor_teaching (professor_slug, name_key, term_desc, term_codes, "
                        "course_codes, match_method, scraped_at) "
                        "VALUES (%s, 'larry ginsberg', 'Fall 2025', '202610', 'CS2500', 'exact', now())", (LOSER,))
        else:
            cur.execute("INSERT INTO banner_course_instructors (subject_course, instructor_key, professor_slug, "
                        "match_method, terms_taught, sections, first_term_code, last_term_code, last_term_label) "
                        "VALUES ('CS2500', 'larry ginsberg', %s, 'exact', 1, 1, '202610', '202610', 'Fall 2025')",
                        (LOSER,))
    pg.commit()
    before = snapshot(pg)
    result = run(pg)
    assert result["ok"] is False
    assert f"{LOSER}: Banner teaching attaches to the loser; pair is the wrong way round" in result["problems"]
    assert snapshot(pg) == before


def test_unwritable_log_path_commits_nothing(pg, tmp_path):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z")
    before = snapshot(pg)
    with pytest.raises(OSError):
        run(pg, log_path=tmp_path / "missing-dir" / "log.json")
    assert snapshot(pg) == before


def test_existing_log_file_is_never_truncated(pg, tmp_path):
    log_path = tmp_path / "log.json"
    log_path.write_text("keep me")
    before = snapshot(pg)
    with pytest.raises(FileExistsError):
        run(pg, log_path=log_path)
    assert snapshot(pg) == before
    assert log_path.read_text() == "keep me"


def test_dry_run_lists_every_rating_collision_without_comments(pg, capsys):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z", account="acct-hash-1234567890")
    insert(pg, SURVIVOR, "CS2500", "2026-02-01T00:00:00Z", account="acct-hash-1234567890")
    with pg.cursor() as cur:
        cur.execute("UPDATE survey_ratings SET comment = 'SECRET COMMENT', comment_status = 'approved'")
    pg.commit()
    older_id = rows(pg, "SELECT id FROM survey_ratings WHERE professor_slug = %s", (LOSER,))[0]["id"]
    assert run(pg, dry_run=True)["ok"]
    out = capsys.readouterr().out
    assert f"Rating collision: deleted {older_id}" in out
    assert "account acct-hash-1" in out and "acct-hash-1234567890" not in out
    assert "CS2500" in out and "2026-01-01" in out
    assert "SECRET COMMENT" not in out


def test_rating_collision_is_printed_in_real_runs_too(pg, capsys):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z", device="device-hash-abcdefghij")
    insert(pg, SURVIVOR, "CS2500", "2026-02-01T00:00:00Z", device="device-hash-abcdefghij")
    assert run(pg)["ok"]
    out = capsys.readouterr().out
    assert "Rating collision: deleted" in out and "device device-hash-" in out


def add_review(pg, name_key):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO rmp_reviews (professor_name, name_key) VALUES ('x', %s) RETURNING id",
                    (name_key,))
        rid = cur.fetchone()[0]
    pg.commit()
    return rid


def test_rmp_reviews_keyed_to_the_loser_are_rekeyed_to_the_survivor(pg, tmp_path):
    mine = add_review(pg, "larry ginsberg")
    other = add_review(pg, "someone else")
    log_path = tmp_path / "log.json"
    assert run(pg, log_path=log_path)["ok"]
    assert rows(pg, "SELECT id, name_key FROM rmp_reviews ORDER BY id") == [
        {"id": mine, "name_key": "laurance ginsberg"}, {"id": other, "name_key": "someone else"}]
    moved = [e for e in json.loads(log_path.read_text()) if e["table"] == "rmp_reviews"]
    assert moved == [{"pair": LOSER, "table": "rmp_reviews", "action": "update", "row": {"id": mine}}]


def alias(pg, key, slug, status="approved", source="manual"):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professor_aliases (alias_key, slug, source, status) VALUES (%s, %s, %s, %s)",
                    (key, slug, source, status))
    pg.commit()


def aliases(pg, slug=SURVIVOR):
    return rows(pg, "SELECT alias_key, source, status FROM professor_aliases WHERE slug = %s "
                    "ORDER BY alias_key", (slug,))


def test_old_name_becomes_approved_whole_name_and_word_aliases(pg):
    assert run(pg)["ok"]
    assert aliases(pg) == [{"alias_key": "larry", "source": "merge", "status": "approved"},
                           {"alias_key": "larry ginsberg", "source": "merge", "status": "approved"}]


def test_alias_word_approved_for_someone_else_is_skipped(pg):
    alias(pg, "larry", "larry-bird")
    assert run(pg)["ok"]
    assert [a["alias_key"] for a in aliases(pg)] == ["larry ginsberg"]


def second_pair(pg, old_name):
    loser, survivor = "tom-kelley", "thomas-kelley"
    with pg.cursor() as cur:
        for slug, name in ((loser, old_name), (survivor, "Thomas Kelley")):
            cur.execute("INSERT INTO professors (slug, name, name_key, origin) VALUES (%s, %s, %s, 'rmp')",
                        (slug, name, name.lower()))
    pg.commit()
    return dict(PAIR, loser_slug=loser, survivor_slug=survivor, survivor_key="thomas kelley", old_name=old_name)


def test_word_alias_is_not_claimed_by_an_earlier_pair_in_the_same_run(pg):
    # Both old names start with "larry"; neither survivor's name has it.
    other = second_pair(pg, "Larry Kelley")
    assert run(pg, pairs=(PAIR, other))["ok"]
    assert "larry" in [a["alias_key"] for a in aliases(pg)]
    assert "larry" in [a["alias_key"] for a in aliases(pg, "thomas-kelley")]


def test_skipped_word_alias_is_printed(pg, capsys):
    alias(pg, "larry", "larry-bird")
    assert run(pg, dry_run=True)["ok"]
    assert f"Word alias skipped: larry-ginsberg 'larry' already approved for larry-bird" in capsys.readouterr().out


def test_one_character_words_get_no_word_alias(pg):
    pair = dict(PAIR, old_name="J. Larry Ginsberg")
    assert run(pg, pairs=(pair,))["ok"]
    assert [a["alias_key"] for a in aliases(pg)] == ["j larry ginsberg", "larry"]


def test_loser_alias_the_survivor_has_is_dropped_and_rejected_stays_rejected(pg):
    alias(pg, "lg", LOSER)
    alias(pg, "lg", SURVIVOR, status="pending")
    alias(pg, "lgx", LOSER)
    alias(pg, "larry", SURVIVOR, status="rejected")
    assert run(pg)["ok"]
    assert rows(pg, "SELECT slug FROM professor_aliases WHERE alias_key = 'lg'") == [{"slug": SURVIVOR}]
    assert rows(pg, "SELECT status FROM professor_aliases WHERE alias_key = 'lg'") == [{"status": "pending"}]
    assert rows(pg, "SELECT slug FROM professor_aliases WHERE alias_key = 'lgx'") == [{"slug": SURVIVOR}]
    assert rows(pg, "SELECT status, source FROM professor_aliases WHERE alias_key = 'larry' AND slug = %s",
                (SURVIVOR,)) == [{"status": "rejected", "source": "manual"}]
    assert rows(pg, "SELECT 1 FROM professor_aliases WHERE slug = %s", (LOSER,)) == []


def set_photo(pg, slug, url, x, y):
    with pg.cursor() as cur:
        cur.execute("UPDATE professors SET image_url = %s, focus_x = %s, focus_y = %s WHERE slug = %s",
                    (url, x, y, slug))
    pg.commit()


def photo(pg, slug):
    return rows(pg, "SELECT image_url, focus_x, focus_y FROM professors WHERE slug = %s", (slug,))[0]


def test_photo_copied_only_when_survivor_has_none(pg):
    set_photo(pg, LOSER, "https://img/loser.jpg", 0.25, 0.75)
    assert run(pg)["ok"]
    assert photo(pg, SURVIVOR) == {"image_url": "https://img/loser.jpg", "focus_x": 0.25, "focus_y": 0.75}


def test_photo_move_logs_survivors_previous_values(pg, tmp_path):
    set_photo(pg, SURVIVOR, None, 50, 30)
    set_photo(pg, LOSER, "https://img/loser.jpg", 0.25, 0.75)
    log_path = tmp_path / "log.json"
    assert run(pg, log_path=log_path)["ok"]
    moved = [e for e in json.loads(log_path.read_text())
             if e["table"] == "professors" and e["action"] == "update"]
    assert len(moved) == 1
    assert moved[0]["row"] == {"slug": SURVIVOR, "old_image_url": None, "old_focus_x": 50, "old_focus_y": 30}


def test_photo_kept_when_survivor_has_one(pg):
    set_photo(pg, LOSER, "https://img/loser.jpg", 0.25, 0.75)
    set_photo(pg, SURVIVOR, "https://img/survivor.jpg", 0.5, 0.5)
    assert run(pg)["ok"]
    assert photo(pg, SURVIVOR) == {"image_url": "https://img/survivor.jpg", "focus_x": 0.5, "focus_y": 0.5}


def test_reddit_rows_move_and_duplicate_sentiment_is_dropped(pg):
    with pg.cursor() as cur:
        for mid, slug in (("m1", LOSER), ("m2", SURVIVOR)):
            cur.execute("INSERT INTO reddit_mentions (mention_id, source_type, source_id, professor_slug, "
                        "name_key, method) VALUES (%s, 'comment', %s, %s, 'k', 'exact')", (mid, mid, slug))
        for sid, slug in (("c1", LOSER), ("c2", LOSER), ("c1", SURVIVOR)):
            cur.execute("INSERT INTO reddit_sentiment (source_type, source_id, professor_slug, sentiment, score) "
                        "VALUES ('comment', %s, %s, 'positive', 0.5)", (sid, slug))
    pg.commit()
    assert run(pg)["ok"]
    assert rows(pg, "SELECT mention_id, professor_slug FROM reddit_mentions ORDER BY mention_id") == [
        {"mention_id": "m1", "professor_slug": SURVIVOR}, {"mention_id": "m2", "professor_slug": SURVIVOR}]
    assert rows(pg, "SELECT source_id, professor_slug FROM reddit_sentiment ORDER BY source_id") == [
        {"source_id": "c1", "professor_slug": SURVIVOR}, {"source_id": "c2", "professor_slug": SURVIVOR}]


def test_department_report_lists_only_differences(pg, capsys):
    other = ("other-loser", "other-survivor")
    with pg.cursor() as cur:
        cur.execute("UPDATE professors SET department = 'Physics' WHERE slug = %s", (LOSER,))
        cur.execute("UPDATE professors SET department = 'Chemistry' WHERE slug = %s", (SURVIVOR,))
        for slug in other:
            cur.execute("INSERT INTO professors (slug, name, name_key, origin, department) "
                        "VALUES (%s, %s, %s, 'rmp', 'Math')", (slug, slug, slug))
    pg.commit()
    same = dict(PAIR, loser_slug=other[0], survivor_slug=other[1], survivor_key=other[1], old_name="Other Loser")
    pairs = [PAIR, same, dict(PAIR, loser_slug="")]
    with pg.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        assert merge_professors.department_report(cur, pairs) == [(LOSER, "Physics", SURVIVOR, "Chemistry")]
    pg.commit()
    assert run(pg, pairs=pairs, dry_run=True)["ok"]
    assert "Physics" in capsys.readouterr().out


def mention(pg, mid, source_id, slug):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO reddit_mentions (mention_id, source_type, source_id, professor_slug, "
                    "name_key, method) VALUES (%s, 'comment', %s, %s, 'k', 'exact')", (mid, source_id, slug))
    pg.commit()


def test_reddit_mention_of_a_comment_both_pages_have_is_dropped(pg, tmp_path):
    mention(pg, "m1", "c1", LOSER)
    mention(pg, "m2", "c1", SURVIVOR)
    mention(pg, "m3", "c2", LOSER)
    log_path = tmp_path / "log.json"
    assert run(pg, log_path=log_path)["ok"]
    assert rows(pg, "SELECT mention_id, professor_slug FROM reddit_mentions ORDER BY mention_id") == [
        {"mention_id": "m2", "professor_slug": SURVIVOR}, {"mention_id": "m3", "professor_slug": SURVIVOR}]
    dropped = [e for e in json.loads(log_path.read_text())
               if e["table"] == "reddit_mentions" and e["action"] == "delete"]
    assert [e["row"]["mention_id"] for e in dropped] == ["m1"]


BODY = "a long enough comment body to count as meaningful text for the corpus"


def seed_corpus(pg):
    """Reddit comment c1 on both pages, c2 on the loser only, and an RMP review on the loser."""
    mention(pg, "m1", "c1", LOSER)
    mention(pg, "m2", "c1", SURVIVOR)
    mention(pg, "m3", "c2", LOSER)
    with pg.cursor() as cur:
        for sid in ("c1", "c2"):
            cur.execute("INSERT INTO reddit_text (source_id, source_type, body) VALUES (%s, 'comment', %s)",
                        (sid, BODY + sid))
        cur.execute("INSERT INTO rmp_reviews (professor_name, name_key, comment, course_code) "
                    "VALUES ('Larry Ginsberg', 'larry ginsberg', %s, 'CS2500')", (BODY,))
    pg.commit()


def plans(pg):
    q = query_fn(pg)
    return [load_evidence.plan_source(pg, "reddit", load_evidence.build_reddit_rows(q)),
            load_evidence.plan_source(pg, "rmp", load_evidence.build_rmp_rows(q))]


def test_evidence_moves_so_the_next_corpus_build_prunes_nothing(pg):
    seed_corpus(pg)
    q = query_fn(pg)
    load_evidence.upsert_evidence(pg, load_evidence.build_reddit_rows(q) + load_evidence.build_rmp_rows(q))
    assert rows(pg, "SELECT count(*) AS n FROM evidence WHERE professor_slug = %s", (LOSER,)) == [{"n": 3}]
    assert run(pg)["ok"]
    assert rows(pg, "SELECT count(*) AS n FROM evidence WHERE professor_slug = %s", (LOSER,)) == [{"n": 0}]
    assert rows(pg, "SELECT source, source_ref FROM evidence ORDER BY source, source_ref") == [
        {"source": "reddit", "source_ref": "c1"}, {"source": "reddit", "source_ref": "c2"},
        {"source": "rmp", "source_ref": rows(pg, "SELECT id::text AS id FROM rmp_reviews")[0]["id"]}]
    for p in plans(pg):
        assert p["stale_ids"] == [] and p["n_changed"] == 0, p


def test_survivor_with_a_truncated_name_gets_the_full_one(pg, tmp_path, monkeypatch):
    monkeypatch.setattr(merge_professors, "RENAMES", {SURVIVOR: "Laurance Ginsberg-Smith"})
    log_path = tmp_path / "log.json"
    assert run(pg, log_path=log_path)["ok"]
    for table in ("professors", "professors_catalog"):
        assert rows(pg, f"SELECT name FROM {table} WHERE slug = %s", (SURVIVOR,)) == [
            {"name": "Laurance Ginsberg-Smith"}]
    renamed = [e["row"] for e in json.loads(log_path.read_text())
               if e["table"] == "professors" and e["action"] == "update" and "old_name" in e["row"]]
    assert renamed == [{"slug": SURVIVOR, "old_name": "Laurance Ginsberg"}]


def test_wolter_gustafson_survivor_is_renamed():
    from prof_aliases import MERGED_SLUGS
    assert merge_professors.RENAMES == {"melissa-wolter-gustaf": "Melissa Wolter-Gustafson"}
    assert MERGED_SLUGS["melissa-wolter-gustafson"] == "melissa-wolter-gustaf"


def test_survivor_key_that_differs_from_the_stored_name_key_fails_precheck(pg):
    before = snapshot(pg)
    result = run(pg, pairs=(dict(PAIR, survivor_key="laurance ginsburg"),))
    assert result["ok"] is False
    assert (f"{SURVIVOR}: survivor_key 'laurance ginsburg' is not its name_key 'laurance ginsberg'"
            in result["problems"])
    assert snapshot(pg) == before


def test_rmp_reviews_under_the_losers_stored_key_are_rekeyed(pg):
    with pg.cursor() as cur:
        cur.execute("UPDATE professors SET name_key = 'larry ginsberg jr' WHERE slug = %s", (LOSER,))
    pg.commit()
    stored = add_review(pg, "larry ginsberg jr")
    written = add_review(pg, "larry ginsberg")
    assert run(pg)["ok"]
    assert rows(pg, "SELECT id, name_key FROM rmp_reviews ORDER BY id") == [
        {"id": stored, "name_key": "laurance ginsberg"}, {"id": written, "name_key": "laurance ginsberg"}]


def test_log_that_cannot_be_serialized_commits_nothing(pg, tmp_path, monkeypatch):
    insert(pg, LOSER, "CS2500", "2026-01-01T00:00:00Z")
    before = snapshot(pg)

    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(merge_professors.json, "dumps", broken)
    with pytest.raises(OSError):
        run(pg, log_path=tmp_path / "log.json")
    assert snapshot(pg) == before
    assert not (tmp_path / "log.json").exists()


def test_pending_professor_resolved_to_the_loser_points_to_the_survivor(pg):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO survey_pending_professors (id, name, name_key, status, resolved_slug) "
                    "VALUES (%s, 'Larry G', 'larry g', 'merged', %s)", (str(uuid.uuid4()), LOSER))
    pg.commit()
    assert run(pg)["ok"]
    assert rows(pg, "SELECT resolved_slug FROM survey_pending_professors") == [{"resolved_slug": SURVIVOR}]


def test_sweep_moves_rows_written_to_the_loser_after_the_merge(pg, tmp_path):
    assert run(pg)["ok"]
    # A rating whose request checked the page before the merge committed lands afterwards.
    insert(pg, LOSER, "CS2500", "2026-03-01T00:00:00Z")
    bookmark(pg, "u1", LOSER)
    view(pg, LOSER)
    log_path = tmp_path / "sweep.json"
    result = merge_professors.sweep(pg, [PAIR], log_path=log_path)
    assert result["counts"] == {"survey_ratings.update": 1, "bookmarks.update": 1, "page_views.update": 1}
    assert rows(pg, "SELECT professor_slug FROM survey_ratings") == [{"professor_slug": SURVIVOR}]
    assert rows(pg, "SELECT item_key FROM bookmarks") == [{"item_key": SURVIVOR}]
    assert rows(pg, "SELECT item_key FROM page_views") == [{"item_key": SURVIVOR}]
    assert len(json.loads(log_path.read_text())) == 3


def test_sweep_skips_pairs_not_merged_yet(pg):
    insert(pg, LOSER, "CS2500", "2026-03-01T00:00:00Z")
    assert merge_professors.sweep(pg, [PAIR])["counts"] == {}
    assert rows(pg, "SELECT professor_slug FROM survey_ratings") == [{"professor_slug": LOSER}]


# ── --only, and a loser whose Banner teaching is spelled as the survivor's old name ──

V_LOSER, V_SURVIVOR = "rachel-villari", "rachel-larsen"
V_PAIR = {"loser_slug": V_LOSER, "survivor_slug": V_SURVIVOR, "survivor_key": "rachel larsen",
          "banner_key": "rachel villari", "old_name": "Rachel Villari", "evidence": "test"}


def seed_larsen(pg, villari_photo="https://img/villari.png"):
    """Villari (RMP page, has the photo) and Larsen (Banner page, no photo)."""
    with pg.cursor() as cur:
        for slug, name, key, origin, photo_url in (
                (V_LOSER, "Rachel Villari", "rachel villari", "rmp", villari_photo),
                (V_SURVIVOR, "Rachel Larsen", "rachel larsen", "banner", None)):
            dept, college = ("Visual Arts", "CAMD") if slug == V_LOSER else ("Psychology", "CSSH")
            cur.execute("INSERT INTO professors (slug, name, name_key, origin, image_url, department, college) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)", (slug, name, key, origin, photo_url, dept, college))
            cur.execute("INSERT INTO professors_catalog (slug, name, name_key, department, college) "
                        "VALUES (%s, %s, %s, %s, %s)", (slug, name, key, dept, college))
    pg.commit()


def bci(pg, slug, subject_course, instructor_key, name_key, method="name_key", instructor_keys=None):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO banner_course_instructors (subject_course, instructor_key, instructor_name, "
                    "professor_slug, name_key, match_method, terms_taught, sections, first_term_code, "
                    "last_term_code, last_term_label, instructor_keys) "
                    "VALUES (%s, %s, 'x', %s, %s, %s, 7, 7, '202310', '202630', 'Fall 2026', %s)",
                    (subject_course, instructor_key, slug, name_key, method, instructor_keys))
    pg.commit()


def teaching(pg, slug, name_key, term_desc="Fall 2026", term_codes="202710", courses="EEAM2000", campuses=None):
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professor_teaching (professor_slug, name_key, term_desc, term_codes, "
                    "course_codes, campuses, match_method, scraped_at) VALUES (%s, %s, %s, %s, %s, %s, "
                    "'name_key', now())", (slug, name_key, term_desc, term_codes, courses, campuses))
    pg.commit()


def test_only_merges_just_the_named_pair(pg):
    seed_larsen(pg)
    assert run(pg, pairs=(PAIR, V_PAIR), only=[V_LOSER])["ok"]
    assert {r["slug"] for r in rows(pg, "SELECT slug FROM professors")} == {LOSER, SURVIVOR, V_SURVIVOR}


def test_only_is_not_blocked_by_pairs_that_are_already_merged(pg):
    assert run(pg)["ok"]                      # Ginsberg merged earlier
    seed_larsen(pg)
    assert run(pg, pairs=(PAIR, V_PAIR))["ok"] is False
    assert run(pg, pairs=(PAIR, V_PAIR), only=[V_LOSER, V_LOSER])["ok"]   # repeats are harmless
    assert rows(pg, "SELECT slug FROM professors WHERE slug = %s", (V_LOSER,)) == []


def test_only_with_an_unknown_slug_is_an_error_and_writes_nothing(pg):
    seed_larsen(pg)
    before = snapshot(pg)
    with pytest.raises(ValueError, match="no-such-slug"):
        run(pg, pairs=(PAIR, V_PAIR), only=[V_LOSER, "no-such-slug"])
    with pytest.raises(ValueError):
        run(pg, pairs=(PAIR, V_PAIR), only=[SURVIVOR])     # a survivor is not a loser
    assert snapshot(pg) == before


def test_without_only_every_pair_runs(pg):
    seed_larsen(pg)
    assert run(pg, pairs=(PAIR, V_PAIR))["ok"]
    assert {r["slug"] for r in rows(pg, "SELECT slug FROM professors")} == {SURVIVOR, V_SURVIVOR}


def test_only_filters_the_sweep_too(pg):
    seed_larsen(pg)
    assert run(pg, pairs=(PAIR, V_PAIR))["ok"]
    bookmark(pg, "u1", LOSER)
    bookmark(pg, "u2", V_LOSER)
    result = merge_professors.sweep(pg, [PAIR, V_PAIR], only=[V_LOSER])
    assert result["counts"] == {"bookmarks.update": 1}
    assert rows(pg, "SELECT user_sub, item_key FROM bookmarks ORDER BY user_sub") == [
        {"user_sub": "u1", "item_key": LOSER}, {"user_sub": "u2", "item_key": V_SURVIVOR}]


def test_alias_mapped_loser_teaching_moves_to_the_survivor_and_is_logged(pg, tmp_path):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari", instructor_keys="rachel villari")
    bci(pg, V_LOSER, "EEAM3000", "rachel villari", "rachel villari", instructor_keys=None)
    teaching(pg, V_LOSER, "rachel villari", "Fall 2025")
    bci(pg, V_SURVIVOR, "EXED6000", "rachel larsen", "rachel larsen")      # the survivor's own, untouched
    log_path = tmp_path / "log.json"
    result = run(pg, pairs=(V_PAIR,), log_path=log_path)
    assert result["ok"]
    assert rows(pg, "SELECT subject_course, professor_slug, name_key, match_method "
                    "FROM banner_course_instructors ORDER BY subject_course") == [
        {"subject_course": "EEAM2000", "professor_slug": V_SURVIVOR, "name_key": "rachel larsen",
         "match_method": "banner_alias"},
        {"subject_course": "EEAM3000", "professor_slug": V_SURVIVOR, "name_key": "rachel larsen",
         "match_method": "banner_alias"},
        {"subject_course": "EXED6000", "professor_slug": V_SURVIVOR, "name_key": "rachel larsen",
         "match_method": "name_key"}]
    # The Banner rows keep the spelling Banner uses: the matcher keys on it.
    assert {r["instructor_key"] for r in rows(pg, "SELECT instructor_key FROM banner_course_instructors")} \
        == {"rachel villari", "rachel larsen"}
    assert rows(pg, "SELECT professor_slug, name_key, term_desc, match_method FROM professor_teaching "
                    "WHERE name_key LIKE 'rachel%%'") == [
        {"professor_slug": V_SURVIVOR, "name_key": "rachel larsen", "term_desc": "Fall 2025",
         "match_method": "banner_alias"}]
    assert result["counts"]["banner_course_instructors.update"] == 2
    assert result["counts"]["professor_teaching.update"] == 1
    log = json.loads(log_path.read_text())
    moved = {(e["table"], e["row"].get("subject_course") or e["row"]["term_desc"]): e["row"]
             for e in log if e["table"] in ("banner_course_instructors", "professor_teaching")}
    assert moved[("banner_course_instructors", "EEAM2000")] == {
        "subject_course": "EEAM2000", "instructor_key": "rachel villari", "old_professor_slug": V_LOSER,
        "old_name_key": "rachel villari", "old_match_method": "name_key"}
    assert moved[("professor_teaching", "Fall 2025")] == {
        "term_desc": "Fall 2025", "new_name_key": "rachel larsen", "old_name_key": "rachel villari",
        "old_professor_slug": V_LOSER, "old_match_method": "name_key"}
    assert all(e["action"] == "update" and e["pair"] == V_LOSER for e in log
               if e["table"] in ("banner_course_instructors", "professor_teaching"))


def test_a_term_both_teach_folds_the_losers_courses_into_the_survivors_row(pg, tmp_path):
    seed_larsen(pg)
    teaching(pg, V_LOSER, "rachel villari", "Fall 2026", "202710", "EEAM2000,EXED6000", "Boston|Oakland, CA")
    teaching(pg, V_LOSER, "rachel villari", "Fall 2025")
    teaching(pg, V_SURVIVOR, "rachel larsen", "Fall 2026", "202710,202714", "EXED6000", "Boston")
    log_path = tmp_path / "log.json"
    assert run(pg, pairs=(V_PAIR,), log_path=log_path)["ok"]
    assert rows(pg, "SELECT professor_slug, name_key, term_desc, term_codes, course_codes, campuses "
                    "FROM professor_teaching WHERE name_key LIKE 'rachel%%' ORDER BY term_desc") == [
        {"professor_slug": V_SURVIVOR, "name_key": "rachel larsen", "term_desc": "Fall 2025",
         "term_codes": "202710", "course_codes": "EEAM2000", "campuses": None},
        {"professor_slug": V_SURVIVOR, "name_key": "rachel larsen", "term_desc": "Fall 2026",
         "term_codes": "202710,202714", "course_codes": "EEAM2000,EXED6000", "campuses": "Boston|Oakland, CA"}]
    log = json.loads(log_path.read_text())
    folded = [e["row"] for e in log if e["table"] == "professor_teaching" and "old_course_codes" in e["row"]]
    assert folded == [{"name_key": "rachel larsen", "term_desc": "Fall 2026", "old_term_codes": "202710,202714",
                       "old_course_codes": "EXED6000", "old_campuses": "Boston"}]
    deletes = [e for e in log if e["table"] == "professor_teaching" and e["action"] == "delete"]
    assert len(deletes) == 1
    assert deletes[0]["row"]["name_key"] == "rachel villari" and deletes[0]["row"]["term_desc"] == "Fall 2026"
    assert deletes[0]["row"]["professor_slug"] == V_LOSER       # full row, so undo can restore it


def test_a_course_both_taught_keeps_the_survivors_row_and_drops_the_losers(pg, tmp_path):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EXED6000", "rachel villari", "rachel villari")
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari")
    bci(pg, V_SURVIVOR, "EXED6000", "rachel larsen", "rachel larsen")
    log_path = tmp_path / "log.json"
    result = run(pg, pairs=(V_PAIR,), log_path=log_path)
    assert result["ok"]
    assert rows(pg, "SELECT subject_course, instructor_key, professor_slug FROM banner_course_instructors "
                    "ORDER BY subject_course") == [
        {"subject_course": "EEAM2000", "instructor_key": "rachel villari", "professor_slug": V_SURVIVOR},
        {"subject_course": "EXED6000", "instructor_key": "rachel larsen", "professor_slug": V_SURVIVOR}]
    assert result["counts"]["banner_course_instructors.delete"] == 1
    deleted = [e["row"] for e in json.loads(log_path.read_text())
               if e["table"] == "banner_course_instructors" and e["action"] == "delete"]
    assert [(r["subject_course"], r["instructor_key"], r["professor_slug"]) for r in deleted] == [
        ("EXED6000", "rachel villari", V_LOSER)]                   # full row, so undo can restore it


def test_a_course_both_taught_gives_the_survivors_row_the_losers_spellings(pg, tmp_path):
    # Sections Banner files under the old spelling still find the survivor's row (readers
    # match on instructor_keys), as the next Banner refresh's merged row would.
    seed_larsen(pg)
    bci(pg, V_LOSER, "EXED6000", "rachel villari", "rachel villari", instructor_keys="rachel villari")
    bci(pg, V_SURVIVOR, "EXED6000", "rachel larsen", "rachel larsen")          # instructor_keys still NULL
    log_path = tmp_path / "log.json"
    assert run(pg, pairs=(V_PAIR,), log_path=log_path)["ok"]
    assert rows(pg, "SELECT subject_course, instructor_key, instructor_keys, professor_slug "
                    "FROM banner_course_instructors") == [
        {"subject_course": "EXED6000", "instructor_key": "rachel larsen",
         "instructor_keys": "rachel larsen|rachel villari", "professor_slug": V_SURVIVOR}]
    widened = [e["row"] for e in json.loads(log_path.read_text())
               if e["table"] == "banner_course_instructors" and e["action"] == "update"]
    assert widened == [{"subject_course": "EXED6000", "instructor_key": "rachel larsen",
                        "old_instructor_keys": None}]


@pytest.mark.parametrize("bad_row", [
    ("EEAM2000", "villari rachel", "rachel villari", None),                 # key not in BANNER_ALIASES
    ("EEAM2000", "rachel villari", "rachel villari", "rachel villari|villari rachel"),   # merged spelling unmapped
    ("EEAM2000", "rachel villari-smith", "rachel villari", None),
])
def test_loser_teaching_that_does_not_map_to_the_survivor_is_still_refused(pg, bad_row):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EEAM1000", "rachel villari", "rachel villari")        # a mapped row beside it
    subject, key, name_key, keys = bad_row
    bci(pg, V_LOSER, subject, key, name_key, instructor_keys=keys)
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,))
    assert result["ok"] is False
    assert f"{V_LOSER}: Banner teaching attaches to the loser; pair is the wrong way round" in result["problems"]
    assert snapshot(pg) == before


def test_loser_professor_teaching_under_an_unmapped_key_is_refused(pg):
    seed_larsen(pg)
    teaching(pg, V_LOSER, "someone else")
    result = run(pg, pairs=(V_PAIR,))
    assert result["ok"] is False and any("wrong way round" in p for p in result["problems"])


def test_alias_that_maps_to_a_different_survivor_does_not_count(pg):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EEAM2000", "xuezhu lu", "rachel villari")      # BANNER_ALIASES: xuezhu lu -> xuezhu jenny lu
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,))
    assert result["problems"] == [f"{V_LOSER}: Banner teaching attaches to the loser; "
                                  "pair is the wrong way round"]
    assert snapshot(pg) == before


def test_key_that_alias_map_sends_elsewhere_is_refused(pg, monkeypatch):
    seed_larsen(pg)
    monkeypatch.setattr(merge_professors, "ALIAS_MAP", {"rachel villari": "someone else"})
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari")
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,))
    assert result["problems"] == [f"{V_LOSER}: Banner teaching attaches to the loser; "
                                  "pair is the wrong way round"]
    assert snapshot(pg) == before


def test_key_in_alias_map_is_refused_even_when_it_names_the_survivor(pg, monkeypatch):
    # match_one would find it through ALIAS_MAP, whose matches must pass the subject check.
    seed_larsen(pg)
    monkeypatch.setattr(merge_professors, "ALIAS_MAP", {"rachel villari": "rachel larsen"})
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari")
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,))
    assert result["problems"] == [f"{V_LOSER}: Banner teaching attaches to the loser; "
                                  "pair is the wrong way round"]
    assert snapshot(pg) == before


def test_key_that_is_another_live_professors_name_key_is_refused(pg, monkeypatch):
    seed_larsen(pg)
    monkeypatch.setattr(merge_professors, "BANNER_ALIASES", {"rachel vee": "rachel larsen"})
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professors (slug, name, name_key, origin) "
                    "VALUES ('rachel-vee', 'Rachel Vee', 'rachel vee', 'rmp')")
    pg.commit()
    bci(pg, V_LOSER, "EEAM2000", "rachel vee", "rachel villari")
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,))
    assert result["problems"] == [f"{V_LOSER}: Banner teaching attaches to the loser; "
                                  "pair is the wrong way round"]
    assert snapshot(pg) == before


def test_villari_photo_is_copied_to_larsen_who_has_none(pg):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari")
    assert run(pg, pairs=(V_PAIR,))["ok"]
    assert photo(pg, V_SURVIVOR)["image_url"] == "https://img/villari.png"
    assert rows(pg, "SELECT slug FROM professors WHERE slug = %s", (V_LOSER,)) == []


def test_dry_run_of_an_alias_mapped_merge_rolls_back(pg, tmp_path):
    seed_larsen(pg)
    bci(pg, V_LOSER, "EEAM2000", "rachel villari", "rachel villari")
    teaching(pg, V_LOSER, "rachel villari")
    before = snapshot(pg)
    log_path = tmp_path / "log.json"
    result = run(pg, pairs=(V_PAIR,), dry_run=True, log_path=log_path)
    assert result["ok"] and result["counts"]["banner_course_instructors.update"] == 1
    assert result["counts"]["professor_teaching.update"] == 1 and result["counts"]["professors.delete"] == 1
    assert snapshot(pg) == before
    assert not log_path.exists()


def test_larsen_becomes_visual_arts_camd_and_old_values_are_logged(pg, tmp_path):
    seed_larsen(pg)
    log_path = tmp_path / "log.json"
    assert run(pg, pairs=(V_PAIR,), log_path=log_path)["ok"]
    for table in ("professors", "professors_catalog"):
        assert rows(pg, f"SELECT department, college FROM {table} WHERE slug = %s", (V_SURVIVOR,)) == [
            {"department": "Visual Arts", "college": "CAMD"}]
    changed = [(e["table"], e["row"]) for e in json.loads(log_path.read_text())
               if e["action"] == "update" and "old_department" in e["row"]]
    assert changed == [(t, {"slug": V_SURVIVOR, "old_department": "Psychology", "old_college": "CSSH"})
                       for t in ("professors", "professors_catalog")]


def test_department_override_matches_what_the_pipeline_derives():
    from pipeline.names import get_college
    for slug, dept in merge_professors.SURVIVOR_DEPARTMENTS.items():
        assert get_college(dept, None) is not None, slug


def test_dry_run_rolls_back_the_department_change(pg):
    seed_larsen(pg)
    before = snapshot(pg)
    result = run(pg, pairs=(V_PAIR,), dry_run=True)
    assert result["ok"] and result["counts"]["professors.update"] == 2     # photo, department
    assert snapshot(pg) == before
    assert rows(pg, "SELECT department, college FROM professors WHERE slug = %s", (V_SURVIVOR,)) == [
        {"department": "Psychology", "college": "CSSH"}]


def test_sweep_with_dry_run_is_refused_before_connecting(monkeypatch):
    monkeypatch.setattr(merge_professors.load_rmp, "get_connection",
                        lambda: pytest.fail("connected"))
    with pytest.raises(SystemExit) as exc:
        merge_professors.main(["--sweep", "--dry-run", "--only", V_LOSER])
    assert exc.value.code == 2


def test_survivors_not_in_the_override_keep_their_department(pg):
    assert run(pg)["ok"]
    assert rows(pg, "SELECT department FROM professors WHERE slug = %s", (SURVIVOR,)) == [{"department": None}]
