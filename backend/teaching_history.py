"""Who taught what, when, and to how big a room — from NUBanner.

Reads the tables scraper/match_banner_instructors.py builds (Fall 2021 on):

  banner_course_offerings     one row per course: offering pattern, class size,
                              credits, whether it is on the current schedule
  banner_course_instructors   one row per (course, instructor)
  professor_teaching          the current season's chip, one row per professor

Scope is deliberate: this is context for reviews, not a registration tool.
Seats, waitlists, NUpath, meeting times and the course's format are
SearchNEU's job and never leave the scraper.

Pure functions over injected `query`/`query_one`, like professor_full.py.
They raise when the tables are missing; server.py turns that into "no
history" so a page never fails over a decoration.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pipeline.names import tidy_name

# Courses replaced by a redesigned one, not renumbered: the content changed,
# so reviews stay on the old code and the two pages link to each other
# instead. Khoury's published mapping for the Fall 2025 intro sequence:
# khoury.northeastern.edu/current-undergraduate-students/introductory-computing-courses-at-khoury-college
# A pure renumber (same course, new code) belongs in the scraper's
# COURSE_RENAMES instead, where the history is merged.
COURSE_SUCCESSORS = {
    "CS2500": ("CS2000", "Fall 2025"),
    "CS2510": ("CS2100", "Fall 2025"),
    "CS3500": ("CS3100", "Fall 2025"),
}
_PREDECESSORS = {new: (old, since) for old, (new, since) in COURSE_SUCCESSORS.items()}

# Companion sections ("Lab for CS 3100", "Recitation for CS 1800") have their
# own codes in Banner. On a professor's page they repeat the course they
# belong to.
_COMPANION_RE = re.compile(r"^(lab|recitation) for ", re.IGNORECASE)

# The chip is hidden once its row is this old: if the scrape stops, the chip
# vanishes rather than asserting a stale roster through add/drop.
TEACHING_MAX_AGE_DAYS = 21

# Above this many courses the row is a roster artifact, not a teaching load:
# Banner attaches lab coordinators to every section of their programme (three
# physics coordinators each sat on ~150 sections of 9-11 courses in Fall 2026).
# 94% of chips carry 1-3 courses.
TEACHING_MAX_COURSES = 6

# A term label -> Banner's term code. Codes lead with the academic year's
# ending calendar year, so Fall is the one season whose code is a year ahead:
# Fall 2026 is 202710, Spring 2026 202630. Session labels ("Summer 1 2026")
# get their session's code so they window and order like terms.
_LABEL_RE = re.compile(r"^(Fall|Winter|Spring|Summer 1|Summer 2|Summer Full|Summer) (\d{4})$")
_SEASON_CODES = {"Fall": (1, 10), "Winter": (0, 25), "Spring": (0, 30), "Summer 1": (0, 40),
                 "Summer Full": (0, 50), "Summer": (0, 50), "Summer 2": (0, 60)}


def display_name(banner_name):
    """Banner's "Last, First Middle" -> "First Middle Last", then unescaped and recased by tidy_name."""
    if not banner_name:
        return banner_name
    last, sep, first = banner_name.partition(",")
    return tidy_name(f"{first.strip()} {last.strip()}" if sep and first.strip() else banner_name.strip())


def _terms(joined):
    return [t for t in (joined or "").split(",") if t]


def _whole(value):
    return round(value) if value is not None else None


def label_code(label):
    """"Fall 2026" -> 202710, or None when the label isn't a term."""
    m = _LABEL_RE.match((label or "").strip())
    if not m:
        return None
    year_offset, suffix = _SEASON_CODES[m.group(1)]
    return (int(m.group(2)) + year_offset) * 100 + suffix


# What current_term reads. track tells a semester from a CPS quarter.
TERMS_SQL = "SELECT term_label AS label, view_only, track FROM banner_terms"


def current_term_code(terms):
    """banner_terms rows -> the term in progress in the label_code scheme, or
    None when no label is readable. It is the earliest open semester (Banner
    opens next term for registration months before it starts), else the
    earliest open term, else the newest; labels that don't parse are skipped.
    A CPS quarter overlaps the semesters (Winter runs inside Spring, Spring's
    quarter into Summer), so an open one beside an open semester is not it.
    From 2026 one Summer term (…50) runs both sessions, and its Summer 2
    sections are labelled with Summer 2's code (…60), so a summer term in
    progress reaches that code: Summer 2 teaching counts all summer."""
    readable = [(t["view_only"], "Quarter" in (t.get("track") or ""), label_code(t["label"])) for t in terms]
    readable = [r for r in readable if r[2]]
    open_codes = [c for closed, quarter, c in readable if not closed and not quarter] \
        or [c for closed, _, c in readable if not closed]
    code = min(open_codes) if open_codes else max((c for *_, c in readable), default=None)
    return code + 10 if code and code % 100 == 50 else code


def current_term(query):
    """The term in progress (label_code scheme), or None: see current_term_code."""
    return current_term_code(query(TERMS_SQL))


def latest_started(labels, current):
    """The newest of `labels` that is not after the term in progress, or None.
    Banner lists next term's sections months ahead, so "last taught" would
    otherwise name a term that hasn't started. current None leaves labels as is."""
    codes = [(label_code(t), t) for t in labels]
    codes = [(c, t) for c, t in codes if c and (current is None or c <= current)]
    return max(codes)[1] if codes else None


def _newest_first(rows):
    """Rows re-sorted on the last term's label, most recent first. The SQL
    orders by last_term_code, but from 2026 Summer 1 and Summer 2 share one
    code (202650) and only the label names the session. Stable, so the SQL's
    tiebreaks (most terms taught first) hold within a label."""
    return sorted(rows, key=lambda r: -(label_code(r["last_term_label"]) or int(r["last_term_code"])))


# The scraper's season names -> the API's keys.
_SEASON_KEYS = {"Fall": "fall", "Spring": "spring", "Summer 1": "summer1",
                "Summer 2": "summer2", "Summer": "summer"}


def _offering_years(o):
    """Which window years each season ran, plus the course's first academic
    year so a page can tell "not offered" from "didn't exist yet". None for a
    row from before the scraper stored them."""
    if not o.get("offering_years"):
        return None
    stored = json.loads(o["offering_years"])
    return {"window": stored["window"], "first": int(o["first_term_code"][:4]),
            **{key: stored[season] for season, key in _SEASON_KEYS.items()}}


def _course_link(code, since, query_one):
    """The other end of a successor link. hasPage: a course page exists to
    link to (pages are built from course_catalog, i.e. reviewed courses)."""
    offering = query_one(
        "SELECT course_title FROM banner_course_offerings WHERE subject_course = %s",
        (code,))
    page = query_one("SELECT name FROM course_catalog WHERE code = %s", (code,))
    name = (offering or {}).get("course_title") or (page or {}).get("name")
    return {"code": code, "name": name, "since": since, "hasPage": page is not None}


def course_history(code, query, query_one):
    """A course page's history section, or None when Banner knows nothing."""
    offering = query_one("""
        SELECT subject_course, course_title, last_term_label, pattern,
               offering_years, first_term_code, first_term_label,
               median_section_size, credit_hours, offered_now, term_labels
        FROM banner_course_offerings WHERE subject_course = %s
    """, (code,))
    successor = COURSE_SUCCESSORS.get(code)
    predecessor = _PREDECESSORS.get(code)
    if not offering and not successor and not predecessor:
        return None

    instructors = query("""
        SELECT bci.instructor_name, pc.slug AS professor_slug, pc.name AS catalog_name,
               bci.terms_taught, bci.last_term_code, bci.last_term_label, bci.recent_terms,
               bci.avg_enrollment, pc.image_url, pc.focus_x, pc.focus_y,
               pc.total_comments, pc.would_take_again_pct
        FROM banner_course_instructors bci
        LEFT JOIN professors_catalog pc ON pc.slug = bci.professor_slug
        LEFT JOIN banner_terms bt ON bt.term_code = bci.last_term_code
        WHERE bci.subject_course = %s
          -- A professor hidden as inactive has no catalog row; an instructor with no
          -- page is named, unlinked, only if they taught within the pipeline's 5-year
          -- window. That includes a hidden professor Banner refresh just matched to a
          -- new term, until the next Data Refresh gives them their page back.
          AND (pc.slug IS NOT NULL OR bt.year >= EXTRACT(YEAR FROM now()) - 5)
        ORDER BY bci.last_term_code DESC, bci.terms_taught DESC, bci.instructor_name
    """, (code,)) if offering else []

    o = offering or {}
    return {
        "pattern": o.get("pattern"),
        "offeringYears": _offering_years(o),
        "firstOffered": o.get("first_term_label"),
        "lastOffered": o.get("last_term_label"),
        "offeredNow": _terms(o.get("offered_now")),
        # Every term it ran, for course_page's Last Taught, which pops it;
        # [] until the history build stores them.
        "offeredTerms": _terms(o.get("term_labels")),
        "creditHours": o.get("credit_hours"),
        "typicalClassSize": _whole(o.get("median_section_size")),
        "instructors": [{
            "name": r["catalog_name"] or display_name(r["instructor_name"]),
            "slug": r["professor_slug"],
            "termsTaught": r["terms_taught"],
            "lastTerm": r["last_term_label"],
            "recentTerms": _terms(r["recent_terms"]),
            "avgClassSize": _whole(r["avg_enrollment"]),
            "imageUrl": r["image_url"],
            "focusX": r["focus_x"] if r["focus_x"] is not None else 50.0,
            "focusY": r["focus_y"] if r["focus_y"] is not None else 30.0,
            # Their catalog-wide numbers; None for an instructor with no
            # profile. 0% would-take-again is real, as on their page (rmp.pct).
            "totalComments": r["total_comments"],
            "wouldTakeAgainPct": round(r["would_take_again_pct"], 1)
                                 if r["would_take_again_pct"] is not None else None,
        } for r in _newest_first(instructors)],
        "replacedBy": _course_link(*successor, query_one) if successor else None,
        "replaces": _course_link(*predecessor, query_one) if predecessor else None,
    }


def upcoming_instructors(code, query, query_one):
    """What Banner says about a course's coming term, for Ask's "best professor for X" pick,
    or None when Banner knows nothing about the course or the term in progress:
    {"term", "instructors": [{"name", "slug"}], "offered", "replaced_by"}. offered: the course
    runs in the term in progress or a later one, and term is the latest such (the one
    students are registering for: Banner opens it months ahead); instructors may be empty
    when Banner lists no one yet. Not offered: term is the term in progress and
    replaced_by names the course that replaced it, if one did (COURSE_SUCCESSORS)."""
    history = course_history(code, query, query_one)
    if not history:
        return None
    terms = query(TERMS_SQL)
    current = current_term_code(terms)
    if current is None:
        return None
    instructors = history["instructors"]
    offered = set(history.get("offeredTerms") or []) | {t for i in instructors for t in i["recentTerms"]}
    if history.get("lastOffered"):
        offered.add(history["lastOffered"])
    ahead = [(label_code(t), t) for t in offered if (label_code(t) or 0) >= current]
    replaced = (history.get("replacedBy") or {}).get("code")
    if ahead:
        _code, label = max(ahead)
        people = [{"name": i["name"], "slug": i["slug"]} for i in instructors if label in i["recentTerms"]]
        return {"term": label, "instructors": people, "offered": True, "replaced_by": None}
    now = sorted((label_code(t["label"]), t["label"]) for t in terms if (label_code(t["label"]) or 0) >= current)
    if not now:
        return None
    return {"term": now[0][1], "instructors": [], "offered": False, "replaced_by": replaced}


def professor_course_history(slug, query):
    """Every course Banner has this professor teaching since Fall 2021, most
    recently taught first. Labs and recitations are left out."""
    rows = query("""
        SELECT bci.subject_course, bco.course_title, bci.terms_taught,
               bci.last_term_code, bci.last_term_label, bci.recent_terms, bci.avg_enrollment,
               cc.code IS NOT NULL AS has_page
        FROM banner_course_instructors bci
        LEFT JOIN banner_course_offerings bco ON bco.subject_course = bci.subject_course
        LEFT JOIN course_catalog cc ON cc.code = bci.subject_course
        WHERE bci.professor_slug = %s
        ORDER BY bci.last_term_code DESC, bci.terms_taught DESC, bci.subject_course
    """, (slug,))
    return [{
        "code": r["subject_course"],
        "name": r["course_title"],
        "termsTaught": r["terms_taught"],
        "lastTerm": r["last_term_label"],
        "recentTerms": _terms(r["recent_terms"]),
        "avgClassSize": _whole(r["avg_enrollment"]),
        "hasPage": bool(r["has_page"]),
    } for r in _newest_first(rows) if not _COMPANION_RE.match(r["course_title"] or "")]


def teaching_now(name_key, query, query_one, now=None):
    """The current-season chip, or None.

    None means "nothing to say", never "not teaching": about a third of
    Banner's instructors have no catalog match, so absence is ignorance.
    """
    row = query_one("""
        SELECT term_desc, course_codes, campuses, scraped_at
        FROM professor_teaching WHERE name_key = %s
        ORDER BY scraped_at DESC LIMIT 1
    """, (name_key,))
    if not row:
        return None

    now = now or datetime.now(timezone.utc)
    scraped_at = row.get("scraped_at")
    if scraped_at is not None:
        if scraped_at.tzinfo is None:
            scraped_at = scraped_at.replace(tzinfo=timezone.utc)
        if now - scraped_at > timedelta(days=TEACHING_MAX_AGE_DAYS):
            return None

    codes = [c for c in (row.get("course_codes") or "").split(",") if c]
    if not codes or len(codes) > TEACHING_MAX_COURSES:
        return None

    pages = {r["code"] for r in query(
        "SELECT code FROM course_catalog WHERE code IN %s", (tuple(codes),))}
    return {
        "termDesc": row.get("term_desc"),
        "courseCodes": codes,
        # Pipe-joined: campus names contain commas ("Oakland, CA").
        "campuses": [c for c in (row.get("campuses") or "").split("|") if c],
        "linkableCodes": [c for c in codes if c in pages],
    }
