"""The professor page payload: /api/professors/<slug>/full and render.py.

Injectable `query`/`query_one` (the chat_retrieve.py pattern) so it is
unit-tested without a database. At most six statements: the catalog row, the
professor's source_summary rows, RMP reviews, Reddit, Banner teaching history,
then the live student ratings (survey_reviews.py). Those replace the weekly
`survey` rows and their blend, so a rating moves the page's numbers as soon as
it's accepted; its comment shows once a reviewer approves it.

`summary` is the only place blended numbers live; `sources.<name>` holds what
each source measured. A new source adds `sources.<name>` and
`summary.bySource.<name>` and nothing else.
"""

import logging

import psycopg2.errors

import batch_reads
import moderation
import rmp
import survey_reviews
import teaching_awards
import teaching_history
from pipeline.blend import blend
from prof_aliases import ALIAS_MAP, MERGED_SLUGS

log = logging.getLogger(__name__)


def _resolve_professor(slug, query_one):
    """One catalog lookup, slug then name_key fallback (alias-resolved)."""
    prof = query_one("SELECT * FROM professors_catalog WHERE slug = %s", (slug,))
    key = slug.strip().lower()
    if not prof and key in MERGED_SLUGS:
        # A live page still wins over the map, however the slug was cased (before the merge runs).
        prof = (query_one("SELECT * FROM professors_catalog WHERE slug = %s", (key,))
                or query_one("SELECT * FROM professors_catalog WHERE slug = %s", (MERGED_SLUGS[key],)))
    if not prof:
        name_key = slug.strip().lower().replace("-", " ")
        name_key = ALIAS_MAP.get(name_key, name_key)
        prof = query_one("SELECT * FROM professors_catalog WHERE name_key = %s", (name_key,))
    return prof


def build_identity(prof):
    return {
        "slug": prof["slug"],
        "name": prof["name"],
        "department": prof["department"],
        "college": prof.get("college"),
        "imageUrl": prof.get("image_url"),
        "focusX": prof.get("focus_x") if prof.get("focus_x") is not None else 50.0,
        "focusY": prof.get("focus_y") if prof.get("focus_y") is not None else 30.0,
    }


def build_survey_section(row, reviews=()):
    """The `sources.survey` block from the professor's `survey` summary row, plus
    `reviews`, the approved student comments (survey_reviews.shape_reviews).

    Always the same keys. Without survey ratings it is `available: False` with
    every number null, like `rmp.build_section`.
    """
    row = row or {}
    num_ratings = int(row.get("num_ratings") or 0)
    rating = rmp.stat(row.get("rating"), 2)
    available = num_ratings > 0 and rating is not None
    return {
        "available": available,
        "rating": rating if available else None,
        "numRatings": num_ratings,
        "hoursPerWeek": rmp.stat(row.get("hours_per_week"), 1) if available else None,
        "ratingDistribution": rmp.distribution(row.get("rating_distribution")),
        "gradeDistribution": dict(row.get("grade_distribution") or {}),
        "reviews": list(reviews),
    }


def live_summaries(summaries, live_survey):
    """`summaries` with its `survey` and `blend` rows replaced: `live_survey` (from
    survey_reviews.live_summary_rows) and a blend of it with the other sources,
    the same blend the pipeline writes. A blended course keeps its catalog name."""
    names = {r["course_code"]: r["course_name"] for r in summaries}
    names.update({r["course_code"]: r["course_name"] for r in live_survey if r["course_name"]})
    others = [r for r in summaries if r["source"] not in ("survey", "blend")]
    rows = others + list(live_survey)
    return rows + [{**b, "course_name": names.get(b["course_code"])} for b in blend(rows)]


def build_summary(own_rows, reddit_mentions, survey_comments=None):
    """`own_rows`: {source: professor-level summary row}. `survey_comments`, the
    count of approved comments on the RateMyHusky tab, replaces the survey row's
    count so the stat matches the tab, a pending course's comments included;
    None (reviews off) keeps the pipeline's."""
    b = own_rows.get("blend") or {}
    stale_survey = int((own_rows.get("survey") or {}).get("num_comments") or 0)
    if survey_comments is None:
        survey_comments = stale_survey
    return {
        "rating": rmp.stat(b.get("rating"), 2),
        "difficulty": rmp.stat(b.get("difficulty"), 2),
        "wouldTakeAgainPct": rmp.pct(b.get("would_take_again_pct")),
        "numRatings": int(b.get("num_ratings") or 0),
        "numComments": int(b.get("num_comments") or 0) - stale_survey + survey_comments + len(reddit_mentions),
        "hoursPerWeek": rmp.stat(b.get("hours_per_week"), 1),
        "bySource": {src: {"rating": rmp.stat(r.get("rating"), 2), "numRatings": int(r.get("num_ratings") or 0)}
                     for src, r in own_rows.items() if src != "blend"},
    }


def build_courses(course_rows, history, current, survey_counts=None):
    """Reviewed courses (the blend rows) merged on code with the courses Banner
    has them teaching. Taught courses come first in `history`'s order (most
    recently taught, then most terms); the rest follow most-rated first. A
    course Banner lists but no one has rated has no ratings. hasPage: the code
    is in course_catalog, so a course page exists. lastTerm is capped at
    `current` like lastTaught; terms keeps a scheduled term. hoursPerWeek comes
    only from student ratings, so numSurveyRatings (`survey_counts`: code ->
    survey rating count) is the weight for combining courses under a filter."""
    survey_counts = survey_counts or {}
    reviewed = {r["course_code"]: {
        "code": r["course_code"],
        "name": r["course_name"],
        "rating": rmp.stat(r["rating"], 2),
        "difficulty": rmp.stat(r["difficulty"], 2),
        "numRatings": int(r["num_ratings"] or 0),
        "ratingDistribution": rmp.distribution(r["rating_distribution"]),
        "hoursPerWeek": rmp.stat(r.get("hours_per_week"), 1),
        "numSurveyRatings": int(survey_counts.get(r["course_code"]) or 0),
        "hasPage": r["course_name"] is not None,
    } for r in course_rows}
    taught = []
    seen = set()
    for h in history:
        if h["code"] in seen:   # a second Banner instructor key: the newest row wins
            continue
        seen.add(h["code"])
        row = reviewed.pop(h["code"], None) or {
            "code": h["code"], "name": h["name"], "rating": None, "difficulty": None,
            "numRatings": 0, "ratingDistribution": None, "hoursPerWeek": None,
            "numSurveyRatings": 0, "hasPage": h["hasPage"]}
        taught.append({**row, "name": row["name"] or h["name"],   # Banner's title when the catalog has none
                       "terms": h["recentTerms"],
                       "lastTerm": teaching_history.latest_started([h["lastTerm"], *h["recentTerms"]], current)})
    rest = sorted(reviewed.values(), key=lambda c: (-c["numRatings"], c["code"]))
    return taught + [{**c, "terms": [], "lastTerm": None} for c in rest]


def _course_history(slug, query, course_history_for):
    """(courses, current, failed): Banner's courses for the professor, or []
    when they can't be read: history decorates the page and never fails it, and
    failed True keeps the caller from caching the page. `current` is the term in
    progress (teaching_history.current_term), read only when there are courses;
    it keeps lastTaught off a term that hasn't started. A failed read of it
    keeps the courses, with current None and failed True."""
    try:
        courses = course_history_for(slug, query)
    except Exception:
        log.exception("teaching history failed for professor %s", slug)
        return [], None, True
    if not courses:
        return courses, None, False
    try:
        return courses, teaching_history.current_term(query), False
    except Exception:
        log.exception("term in progress failed for professor %s", slug)
        return courses, None, True


def _survey(slug, query):
    """(rows, failed). A database without survey_ratings yet has no student
    reviews and nothing went wrong; any other failure, a missing Banner table
    included, leaves them out and sets failed so the page isn't cached."""
    try:
        return survey_reviews.fetch_rows(slug, query), False
    except psycopg2.errors.UndefinedTable as e:
        if '"survey_ratings"' in str(e):
            return [], False
        log.exception("student reviews failed for professor %s", slug)
        return [], True
    except Exception:
        log.exception("student reviews failed for professor %s", slug)
        return [], True


def _summaries(slug, query):
    return query("""
        SELECT s.professor_slug, s.course_code, s.source, s.rating, s.difficulty, s.would_take_again_pct,
               s.num_ratings, s.num_comments, s.hours_per_week,
               s.rating_distribution, s.grade_distribution, c.name AS course_name
        FROM source_summary s
        LEFT JOIN course_catalog c ON c.code = s.course_code
        WHERE s.professor_slug = %s
    """, (slug,))


def build_payload(slug, query, query_one, sanitize, fetch_reddit_mentions,
                  awards_for=teaching_awards.awards_for,
                  course_history_for=teaching_history.professor_course_history,
                  review_id=None, batch=None):
    """The §4.2 professor payload, or None when no professor matches `slug`.
    Seven statements: catalog row, summaries, RMP reviews, Reddit, then Banner
    history (and the term in progress, when there is history) and the student
    reviews last, so a failure there can't affect the
    reads before it. Awards come from the committed teaching_awards.json, not
    the database. `review_id(uuid)` gives a student review its public id; None
    (reviews off, or no RATING_SECRET) skips the survey read, so no review text
    goes out and the numbers are the last pipeline run's.

    `batch(calls)`, when given, answers the reads after the catalog row in one round trip
    (batch_reads.fetch_all); if it can't, they run one by one."""
    prof = _resolve_professor(slug, query_one)
    if not prof:
        return None
    reads = [lambda q: _summaries(prof["slug"], q),
             lambda q: rmp.fetch_reviews(prof["name_key"], q, sanitize),
             lambda q: fetch_reddit_mentions(prof["slug"], q, moderation.sql_filter("t")),
             lambda q: _course_history(prof["slug"], q, course_history_for),
             lambda q: _survey(prof["slug"], q) if review_id else ([], False),
             lambda q: teaching_history.current_term(q)]   # read by _course_history once it has courses
    done = batch_reads.replaying(reads, batch) if batch else None
    if done is None:
        done = [read(query) for read in reads[:5]]
    summaries, reviews, mentions, (history, current, history_failed), (survey_rows, survey_failed) = done[:5]
    for m in mentions:
        m["body"] = sanitize(m["body"]) if m["body"] else ""
    if review_id and not survey_failed:   # a failed read keeps the pipeline's numbers
        summaries = live_summaries(summaries, survey_reviews.live_summary_rows(survey_rows))
    own = {r["source"]: r for r in summaries if r["course_code"] == ""}
    payload = {
        "version": 2,
        "identity": build_identity(prof),
        "summary": build_summary(own, mentions, survey_reviews.comment_count(survey_rows) if review_id else None),
        "sources": {"rmp": rmp.build_section(own.get("rmp"), prof.get("professor_url"), reviews),
                    "survey": build_survey_section(
                        own.get("survey"), survey_reviews.shape_reviews(survey_rows, review_id, sanitize))},
        "courses": build_courses([r for r in summaries if r["course_code"] and r["source"] == "blend"],
                                 history, current,
                                 {r["course_code"]: r["num_ratings"] for r in summaries
                                  if r["course_code"] and r["source"] == "survey"}),
        "lastTaught": teaching_history.latest_started(
            [t for h in history for t in [h["lastTerm"], *h["recentTerms"]]], current),
        "redditMentions": mentions,
        "awards": awards_for(prof["name_key"]),
    }
    if history_failed or survey_failed:
        payload["_partial"] = True    # private: server.professor_payload pops it
    return payload
