"""merge_professors against the real schema: moves, collisions, dry run, precheck."""

import json
import uuid

import pytest

import merge_professors
from tests.pg.pgutil import rows, truncate

LOSER, SURVIVOR = "larry-ginsberg", "laurance-ginsberg"
PAIR = {"loser_slug": LOSER, "survivor_slug": SURVIVOR, "survivor_key": "laurance ginsberg",
        "banner_key": "laurance ginsberg", "old_name": "Larry Ginsberg", "evidence": "test"}
TABLES = ("professors", "professors_catalog", "professor_teaching", "rmp_links", "survey_ratings",
          "bookmarks", "page_views", "professor_aliases", "reddit_mentions", "reddit_sentiment",
          "banner_course_instructors")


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
