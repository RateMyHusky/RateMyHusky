"""survey_reviews.fetch_rows against real PostgreSQL: the accepted-only filter and
the term enrollment sum over Banner's tables."""

import logging
import uuid

import pytest

import survey_reviews
from tests.pg.pgutil import query_fn, truncate

SLUG = "olin-guha"


@pytest.fixture(autouse=True)
def clean(pg):
    truncate(pg, "survey_ratings", "course_catalog", "banner_terms", "banner_sections",
             "banner_section_instructors", "banner_course_instructors")


def rating(cur, slug, comment, status="accepted", device=None, comment_status="approved"):
    cur.execute(
        "INSERT INTO survey_ratings (id, professor_slug, course_code, term_label, rating, hours, grade, comment, "
        "status, device_hash, new_device, network_type, comment_status) "
        "VALUES (%s, %s, 'PHIL2325', 'Fall 2025', 4, '3-4', 'A', %s, %s, %s, true, 'unknown', %s)",
        (str(uuid.uuid4()), slug, comment, status, device or comment, comment_status))


def section(cur, crn, instructor_key, enrollment):
    cur.execute(
        "INSERT INTO banner_sections (term_code, crn, subject_course, enrollment) VALUES ('202610', %s, 'PHIL2325', %s)",
        (crn, enrollment))
    cur.execute(
        "INSERT INTO banner_section_instructors (term_code, crn, instructor_key, instructor_name) "
        "VALUES ('202610', %s, %s, %s)", (crn, instructor_key, instructor_key))


def seed(pg):
    with pg.cursor() as cur:
        rating(cur, SLUG, "accepted")
        rating(cur, SLUG, "held", status="held")
        rating(cur, "someone-else", "other prof")
        cur.execute(
            "INSERT INTO banner_terms (term_code, term_label, season, season_group, year, view_only, "
            "scraped_closed, section_count, attributed_sections, instructor_count, instructors_source) "
            "VALUES ('202610', 'Fall 2025', 'Fall', 'Fall', 2025, false, true, 3, 3, 2, 'banner')")
        for key, slug in (("guha, olin", SLUG), ("doe, jane", "jane-doe")):
            cur.execute(
                "INSERT INTO banner_course_instructors (subject_course, instructor_key, professor_slug, match_method, "
                "terms_taught, sections, first_term_code, last_term_code, last_term_label) "
                "VALUES ('PHIL2325', %s, %s, 'exact', 1, 1, '202610', '202610', 'Fall 2025')", (key, slug))
        section(cur, "10001", "guha, olin", 9)
        section(cur, "10002", "guha, olin", 8)
        section(cur, "10003", "doe, jane", 100)
    pg.commit()


def test_fetch_rows_returns_accepted_rows_for_the_slug_with_their_term_enrollment(pg):
    seed(pg)
    rows = survey_reviews.fetch_rows(SLUG, query_fn(pg))
    assert [r["comment"] for r in rows] == ["accepted"]
    assert rows[0]["term_enrollment"] == 17   # 9 + 8; the other instructor's 100 is not counted
    assert rows[0]["terms_in_year"] == 1
    assert rows[0]["grade"] == "A"   # for the totals; shape_reviews never sends it


def test_a_comment_no_reviewer_approved_comes_back_null_but_its_rating_still_counts(pg):
    seed(pg)
    with pg.cursor() as cur:
        rating(cur, SLUG, "unread", comment_status="pending")
        cur.execute("INSERT INTO course_catalog (code, name) VALUES ('PHIL2325', 'Ethics')")
    pg.commit()
    rows = survey_reviews.fetch_rows(SLUG, query_fn(pg))
    assert sorted(r["comment"] or "" for r in rows) == ["", "accepted"]
    assert {r["course_name"] for r in rows} == {"Ethics"}
    (prof, course) = survey_reviews.live_summary_rows(rows)
    assert prof["num_ratings"] == 2 and prof["num_comments"] == 1
    assert survey_reviews.comment_count(rows) == 1


def test_terms_in_year_counts_the_professors_terms_of_that_course_that_year(pg):
    seed(pg)
    with pg.cursor() as cur:
        for code, label in (("202650", "Summer 1 2025"), ("202530", "Spring 2025"), ("202710", "Fall 2026")):
            cur.execute(
                "INSERT INTO banner_terms (term_code, term_label, season, season_group, year, view_only, "
                "scraped_closed, section_count, attributed_sections, instructor_count, instructors_source) "
                "VALUES (%s, %s, 'x', 'x', 2025, false, true, 1, 1, 1, 'banner')", (code, label))
        # Summer 1 2025 by this professor counts; Spring 2025 by someone else and Fall 2026 don't.
        for code, crn, key in (("202650", "20001", "guha, olin"), ("202530", "20002", "doe, jane"),
                               ("202710", "20003", "guha, olin")):
            cur.execute("INSERT INTO banner_sections (term_code, crn, subject_course, enrollment) "
                        "VALUES (%s, %s, 'PHIL2325', 5)", (code, crn))
            cur.execute("INSERT INTO banner_section_instructors (term_code, crn, instructor_key, instructor_name) "
                        "VALUES (%s, %s, %s, %s)", (code, crn, key, key))
    pg.commit()
    (row,) = survey_reviews.fetch_rows(SLUG, query_fn(pg))
    assert row["terms_in_year"] == 2


# The per-pair query fetch_rows used before the single-read rewrite, kept as the reference.
_TAUGHT_PER_PAIR = """
                  FROM banner_sections bs
                  JOIN banner_terms bt ON bt.term_code = bs.term_code
                  JOIN banner_section_instructors bsi ON bsi.term_code = bs.term_code AND bsi.crn = bs.crn
                  JOIN banner_course_instructors bci ON bci.instructor_key = bsi.instructor_key
                                                    AND bci.subject_course = bs.subject_course
                 WHERE bci.professor_slug = r.professor_slug AND bs.subject_course = r.course_code"""
_REFERENCE_SQL = f"""
    SELECT r.id, r.professor_slug, r.course_code, c.name AS course_name, r.term_label,
           r.rating, r.difficulty, r.hours, r.grade,
           CASE WHEN r.comment_status = 'approved' THEN r.comment END AS comment,
           r.created_at, r.updated_at, r.hold_reasons,
           (SELECT SUM(bs.enrollment) {_TAUGHT_PER_PAIR} AND bt.term_label = r.term_label) AS term_enrollment,
           (SELECT COUNT(DISTINCT bs.term_code) {_TAUGHT_PER_PAIR}
               AND right(bt.term_label, 4) = right(r.term_label, 4)) AS terms_in_year
    FROM survey_ratings r LEFT JOIN course_catalog c ON c.code = r.course_code
    WHERE r.professor_slug = %s AND r.status = 'accepted'"""


def test_the_single_read_query_returns_what_the_per_row_lookups_returned(pg):
    """Same enrollment and terms-in-year as the per-row subqueries, for every shape of rating:
    a taught term, a term the professor did not teach, another year, a course with no sections,
    a rating on a pending course (no course code), and two instructor keys of one professor in a section."""
    seed(pg)
    with pg.cursor() as cur:
        for code, label in (("202530", "Spring 2025"), ("202710", "Fall 2026")):
            cur.execute(
                "INSERT INTO banner_terms (term_code, term_label, season, season_group, year, view_only, "
                "scraped_closed, section_count, attributed_sections, instructor_count, instructors_source) "
                "VALUES (%s, %s, 'x', 'x', 2025, false, true, 1, 1, 1, 'banner')", (code, label))
        for code, crn in (("202530", "30001"), ("202710", "30002")):
            cur.execute("INSERT INTO banner_sections (term_code, crn, subject_course, enrollment) "
                        "VALUES (%s, %s, 'PHIL2325', 7)", (code, crn))
            cur.execute("INSERT INTO banner_section_instructors (term_code, crn, instructor_key, instructor_name) "
                        "VALUES (%s, %s, 'guha, olin', 'guha, olin')", (code, crn))
        # A second key for the same professor in an already counted section: the sum counts it twice.
        cur.execute("INSERT INTO banner_course_instructors (subject_course, instructor_key, professor_slug, "
                    "match_method, terms_taught, sections, first_term_code, last_term_code, last_term_label) "
                    "VALUES ('PHIL2325', 'guha, o', %s, 'exact', 1, 1, '202610', '202610', 'Fall 2025')", (SLUG,))
        cur.execute("INSERT INTO banner_section_instructors (term_code, crn, instructor_key, instructor_name) "
                    "VALUES ('202610', '10001', 'guha, o', 'guha, o')")
        pending = str(uuid.uuid4())
        cur.execute("INSERT INTO survey_pending_courses (id, code, name) VALUES (%s, 'NEW1', 'New course')", (pending,))
        for course, term in (("PHIL2325", "Spring 2025"), ("PHIL2325", "Fall 2026"), ("PHIL2325", "Spring 2031"),
                             ("PHIL2325", "Fall 2025"), ("MATH1000", "Fall 2025"), (None, "Fall 2025")):
            cur.execute(
                "INSERT INTO survey_ratings (id, professor_slug, course_code, pending_course_id, term_label, rating, "
                "hours, grade, comment, status, device_hash, new_device, network_type) "
                "VALUES (%s, %s, %s, %s, %s, 4, '3-4', 'A', NULL, 'accepted', %s, true, 'unknown')",
                (str(uuid.uuid4()), SLUG, course, None if course else pending, term, str(uuid.uuid4())))
    pg.commit()
    run = query_fn(pg)
    got = {r["id"]: (r["term_enrollment"], r["terms_in_year"]) for r in survey_reviews.fetch_rows(SLUG, run)}
    want = {r["id"]: (r["term_enrollment"], r["terms_in_year"]) for r in run(_REFERENCE_SQL, (SLUG,))}
    assert len(want) == 7 and got == want
    assert (None, 0) in want.values() and any(e for e, _ in want.values())   # the unmatched and a real sum are both in play


def test_the_page_numbers_are_live_and_only_approved_comments_show(pg):
    import json

    from professor_full import build_payload
    from tests.pg.pgutil import truncate as empty
    empty(pg, "professors_catalog", "source_summary", "rmp_reviews")
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professors_catalog (slug, name, name_key) VALUES (%s, 'Olin Guha', 'olin guha')",
                    (SLUG,))
        # Last week's run: RMP 10 at 3.0, and a survey row that no longer matches the table.
        for code, source, score, n in (("", "rmp", 3.0, 10), ("", "survey", 1.0, 7), ("", "blend", 2.4, 17),
                                        ("PHIL2325", "rmp", 3.0, 10)):
            cur.execute("INSERT INTO source_summary (professor_slug, course_code, source, rating, num_ratings, "
                        "rating_distribution) VALUES (%s, %s, %s, %s, %s, %s)",
                        (SLUG, code, source, score, n, json.dumps({"3": n})))
        rating(cur, SLUG, "shown")
        rating(cur, SLUG, "unread", comment_status="pending")
    pg.commit()

    def query_one(sql, params=None):
        return (query_fn(pg)(sql, params) or [None])[0]
    data = build_payload(SLUG, query_fn(pg), query_one, lambda t: t, lambda *a: [],
                         awards_for=lambda k: [], course_history_for=lambda s, q: [], review_id=lambda u: "id")
    assert [r["comment"] for r in data["sources"]["survey"]["reviews"]] == ["shown"]
    assert data["sources"]["survey"]["numRatings"] == 2 and data["sources"]["survey"]["rating"] == 4.0
    assert data["summary"]["numRatings"] == 12
    assert data["summary"]["rating"] == round((3.0 * 10 + 4.0 * 2) / 12, 2)
    assert data["summary"]["numComments"] == 1
    (course,) = data["courses"]
    assert course["code"] == "PHIL2325" and course["numRatings"] == 12
    assert course["ratingDistribution"]["4"] == 2


def _seed_full_professor(pg):
    """A professor with every kind of source the page reads, so batched and one-by-one reads can be compared."""
    import json
    from tests.pg.pgutil import truncate as empty
    seed(pg)
    empty(pg, "professors_catalog", "source_summary", "rmp_reviews", "reddit_mentions", "reddit_text", "reddit_sentiment")
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professors_catalog (slug, name, name_key, department) "
                    "VALUES (%s, 'Olin Guha', 'olin guha', 'Philosophy')", (SLUG,))
        for code, source, score, n in (("", "rmp", 3.5, 10), ("", "survey", 1.0, 7), ("", "blend", 2.4, 17),
                                        ("PHIL2325", "rmp", 3.25, 10), ("PHIL2325", "blend", 3.1, 12)):
            cur.execute("INSERT INTO source_summary (professor_slug, course_code, source, rating, difficulty, "
                        "num_ratings, hours_per_week, rating_distribution) VALUES (%s, %s, %s, %s, 2.75, %s, 4.5, %s)",
                        (SLUG, code, source, score, n, json.dumps({"3": n})))
        for quality, comment in ((4.0, "great"), (2.0, "hard"), (5.0, "")):
            cur.execute("INSERT INTO rmp_reviews (professor_name, name_key, course, course_code, quality, difficulty, "
                        "date, tags, grade, comment) VALUES ('Olin Guha', 'olin guha', 'PHIL2325', 'PHIL2325', %s, 3, "
                        "'2025-03-04 10:00:00 +0000 UTC', 'Caring', 'A', %s)", (quality, comment))
        cur.execute("INSERT INTO reddit_text (source_id, source_type, subreddit, body, score, created_utc, permalink, flagged) "
                    "VALUES ('r1', 'comment', 'NEU', 'liked him', 12, '2025-02-01 12:30:00+00', '/r/NEU/x', false)")
        cur.execute("INSERT INTO reddit_mentions (mention_id, source_type, source_id, professor_slug, name_key, method) "
                    "VALUES ('m1', 'comment', 'r1', %s, 'olin guha', 'exact')", (SLUG,))
        cur.execute("INSERT INTO reddit_sentiment (source_type, source_id, professor_slug, sentiment, score) "
                    "VALUES ('comment', 'r1', %s, 'positive', 0.625)", (SLUG,))
        rating(cur, SLUG, "shown")
        rating(cur, SLUG, "unread", comment_status="pending")
    pg.commit()


def _payload(pg, batch=None):
    from professor_full import build_payload
    from rag.chat_retrieve import fetch_reddit_mentions
    run = query_fn(pg)

    def query_one(sql, params=None):
        return (run(sql, params) or [None])[0]
    return build_payload(SLUG, run, query_one, lambda t: t, fetch_reddit_mentions,
                         awards_for=lambda k: [], review_id=lambda u: "id", batch=batch)


def test_batched_reads_build_the_same_payload_down_to_the_types(pg):
    """repr tells a Decimal from a float and a datetime from its text, which equality would not."""
    import batch_reads
    _seed_full_professor(pg)
    one_by_one = _payload(pg)
    batched = _payload(pg, batch=lambda calls: batch_reads.fetch_all(pg, calls))
    assert one_by_one["redditMentions"] and one_by_one["sources"]["rmp"]["reviews"]   # the seed reached every source
    assert one_by_one["courses"] and one_by_one["sources"]["survey"]["reviews"]
    assert repr(batched) == repr(one_by_one)


def test_a_failed_batch_leaves_the_connection_usable_and_the_payload_unchanged(pg):
    import batch_reads
    _seed_full_professor(pg)
    expected = _payload(pg)

    def batch(calls):
        return batch_reads.fetch_all(pg, calls + [("SELECT * FROM table_that_is_not_there", None)])
    assert repr(_payload(pg, batch=batch)) == repr(expected)


@pytest.fixture
def server_on_pg(pg_url, monkeypatch):
    """The server module on a plain pool to the test DB (live_server's pool demands SSL)."""
    from psycopg2.pool import ThreadedConnectionPool

    import server
    pool = ThreadedConnectionPool(1, 3, pg_url, options="-c timezone=UTC")
    monkeypatch.setattr(server, "_get_pool", lambda: pool)
    monkeypatch.setattr(server, "cache_get", lambda key: None)
    monkeypatch.setattr(server, "cache_set", lambda key, data: None)
    monkeypatch.setattr(server, "SHOW_STUDENT_REVIEWS", True)
    monkeypatch.setattr(server, "RATING_SECRET", "test-secret-0123456789abcdefghijklmnop")  # gitleaks:allow
    server.limiter.reset()
    yield server
    pool.closeall()


def test_full_through_flask_uses_one_batch_and_matches_the_one_by_one_page(server_on_pg, pg, monkeypatch, caplog):
    """The route's own connection handling: the batch really runs on the request's pooled connection,
    and the page is the one the reads would build without it."""
    _seed_full_professor(pg)
    calls = []
    real = server_on_pg._batch_reads
    def spy(c):
        answered = real(c)
        calls.append(len(answered))   # only a batch that came back counts
        return answered
    monkeypatch.setattr(server_on_pg, "_batch_reads", spy)
    client = server_on_pg.app.test_client()
    with caplog.at_level(logging.WARNING, logger="batch_reads"):
        batched = client.get(f"/api/professors/{SLUG}/full")
    assert "batched reads" not in caplog.text
    assert batched.status_code == 200 and calls == [6]          # one batch: five reads and the term in progress
    caplog.clear()
    assert batched.headers["Server-Timing"].startswith('cache;desc="miss", build;dur=')

    def boom(c):
        raise RuntimeError("no batch")
    monkeypatch.setattr(server_on_pg, "_batch_reads", boom)
    with caplog.at_level(logging.WARNING, logger="batch_reads"):
        plain = client.get(f"/api/professors/{SLUG}/full")
    assert "batched reads failed" in caplog.text
    assert plain.status_code == 200 and plain.get_json() == batched.get_json()
