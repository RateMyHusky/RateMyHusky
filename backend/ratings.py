"""Injectable SQL layer for the no-login rating form.

Pure functions that take `query`/`query_one` (read) and `write` (execute+commit,
never fetches) so they can be unit-tested without a live DB. server.py wires
these to the real helpers and owns all HTTP concerns. Every `now` is a
timezone-aware UTC datetime.
"""

import uuid
from datetime import datetime, timedelta, timezone

import rating_checks
from prof_aliases import MERGED_SLUGS, rmp_link_key

# The burst thresholds count prior ratings in the window: the route counts before it saves.
PAIR_BURST = 5  # prior new-device ratings for one professor + course in an hour
PAIR_PACE_FACTOR = 3  # ...and this many times the pair's 30-day mean hourly count
PROF_BURST = 10  # prior ratings for one professor in an hour, any device or course; same pace factor
COURSE_BURST = 20  # prior ratings for one course in an hour, any professor or device; same pace factor
PROF_DAY_BURST = 30  # prior ratings for one professor in a day, no pace factor: a steady drip can't raise it
BURST_PAUSE_HOURS = 72  # a burst still awaiting review holds every new rating in its scope this long
IP_BURST = 10  # prior ratings from one IP hash in an hour
PREFIX_BURST = 25  # prior ratings from one /24 or /64 hash in an hour
COUNTER_MIN = 25  # the "huskies this term" counter is hidden below this
IP_HASH_DAYS = 30
# Model calls at submit a sender may make in a rolling day (moderation_calls rows).
# Campus and Relay share addresses, so there one total replaces the per-IP count.
DEVICE_MODERATION_BUDGET = 3
# The same per signed-in account, which a made-up device token can't reset.
ACCOUNT_MODERATION_BUDGET = 3
IP_MODERATION_BUDGET = 10
SHARED_MODERATION_BUDGET = 100
NEAR_DUPLICATE_DAYS = 30  # how far back a comment can be a near copy of one on the same professor
# skew_week thresholds are starting values to tune against real traffic.
SKEW_DAYS = 7  # the window of new-device ratings for one professor
SKEW_MIN_RATINGS = 8  # at least this many in it, counting the new one
SKEW_DROP = 1.5  # ...averaging this far below the professor's blended mean
SKEW_MAX_STDEV = 1.0  # ...and agreeing this tightly (population stdev)
TERM_START_MONTHS = (1, 5, 9)

# Every survey_ratings column except created_at / updated_at.
RATING_COLUMNS = (
    "id", "professor_slug", "pending_professor_id", "course_code",
    "pending_course_id", "term_label", "rating", "hours", "grade", "comment",
    "comment_hash", "status", "hold_reasons", "device_hash", "new_device",
    "ip_hash", "ip_prefix_hash", "network_type", "fill_seconds", "collection", "difficulty",
    "account_hash", "rater_level", "rater_grad_year", "comment_status", "comment_check", "comment_check_reason", "comment_check_attempts",
    "comment_next_check_at", "comment_checked_at",
)
# Set by the moderation check of the comment's text; NULL without a comment.
CHECK_COLUMNS = RATING_COLUMNS[-5:]

_KEY_COLUMNS = ("professor_slug", "pending_professor_id", "course_code", "pending_course_id")
_KEY_MATCH = " AND ".join(f"{c} IS NOT DISTINCT FROM %s" for c in _KEY_COLUMNS)
_PROF_MATCH = " AND ".join(f"{c} IS NOT DISTINCT FROM %s" for c in _KEY_COLUMNS[:2])
_COURSE_MATCH = " AND ".join(f"{c} IS NOT DISTINCT FROM %s" for c in _KEY_COLUMNS[2:])
_NO_NETWORK_BURST = ("campus", "relay")
# Shared networks: one abusive student must not silence the rest of campus, a relay,
# or a carrier, which shares IPv4 addresses across many subscribers.
FLAG_EXEMPT_NETWORKS = (*_NO_NETWORK_BURST, "mobile")
_BURST_REASONS = ("burst_pair", "burst_prof", "burst_prof_day", "burst_course", "burst_ip", "burst_prefix")
# A held row from a pair burst pauses that pair; a professor or course burst, all of it.
_PAUSE_SQL = (
    "SELECT 1 FROM survey_ratings WHERE status = 'held' AND updated_at >= %s AND ("
    f"(string_to_array(hold_reasons, ',') && ARRAY['burst_pair'] AND {_KEY_MATCH}) OR "
    f"(string_to_array(hold_reasons, ',') && ARRAY['burst_prof', 'burst_prof_day'] AND {_PROF_MATCH}) OR "
    f"(string_to_array(hold_reasons, ',') && ARRAY['burst_course'] AND {_COURSE_MATCH})) LIMIT 1"
)


def term_start(now):
    """The latest Jan 1 / May 1 / Sep 1 00:00 UTC at or before `now`."""
    month = max(m for m in TERM_START_MONTHS if m <= now.month)
    return datetime(now.year, month, 1, tzinfo=timezone.utc)


def huskies_this_term(query_one, now):
    """Ratings submitted this term (accepted and held), or None below COUNTER_MIN."""
    row = query_one("SELECT count(*) AS cnt FROM survey_ratings WHERE created_at >= %s",
                    (term_start(now),))
    count = row["cnt"] if row else 0
    return count if count >= COUNTER_MIN else None


def professor_exists(slug, query_one):
    return query_one("SELECT 1 FROM professors_catalog WHERE slug = %s", (slug,)) is not None


def live_professor_slug(slug, query_one):
    """The slug to rate under: slug while its page exists, else the page it was merged
    into (an old rate link or a tab opened before the merge), else None."""
    for s in (slug, MERGED_SLUGS.get(slug)):
        if s and professor_exists(s, query_one):
            return s
    return None


def course_exists(code, query_one):
    """In the catalog, in Banner, or approved since the last pipeline run rebuilt the catalog."""
    for sql in ("SELECT 1 FROM course_catalog WHERE code = %s",
                "SELECT 1 FROM banner_course_offerings WHERE subject_course = %s",
                "SELECT 1 FROM survey_pending_courses WHERE code = %s AND status = 'approved'"):
        if query_one(sql, (code,)) is not None:
            return True
    return False


# Banner has the professor teaching the course, RMP has reviews of them in it, or a
# reviewer approved a rating held as unverified_pair (an approval keeps its hold_reasons).
# A professor or course approved from the form is in neither source, so that approval is
# the only way its pairs become taught. {code} and {slug} are SQL expressions.
TAUGHT_SQL = (
    "(EXISTS (SELECT 1 FROM banner_course_instructors WHERE subject_course = {code} AND professor_slug = {slug}) "
    "OR EXISTS (SELECT 1 FROM source_summary WHERE course_code = {code} AND professor_slug = {slug} "
    "AND source = 'rmp') "
    "OR EXISTS (SELECT 1 FROM survey_ratings WHERE course_code = {code} AND professor_slug = {slug} "
    "AND status = 'accepted' AND string_to_array(hold_reasons, ',') @> ARRAY['unverified_pair']))"
)


def pair_taught(slug, code, query_one):
    row = query_one(f"SELECT {TAUGHT_SQL.format(code='%s', slug='%s')} AS taught", (code, slug) * 3)
    return bool(row and row["taught"])


# Banner can check a term when it has this professor teaching this course at all, has
# scraped instructors for a term of that season and year, and has an instructor on every
# section of the course in it: a TBA section or a sections-only term could be theirs.
# Seasons match on Banner's season_group, so all of a year's summer sessions are one (from
# 2026 one "Summer 2026" term holds Summer 1 and 2), and CPS's Winter quarter counts as
# Spring: the form doesn't offer Winter. Sections never looked up don't count as gaps.
# A merged professor's older spellings are in instructor_keys. A reviewer's approval of a
# rating held as unverified_term vouches for that term's season, as TAUGHT_SQL does for a pair.
# Copies of scraper/banner_api's _PATTERN_SEASON and NON_TEACHING_SCHEDULE_TYPES: the server
# deploys without scraper/. tests/test_ratings.py keeps them in step.
_PATTERN_SEASON = {"Winter": "Spring"}
NON_TEACHING_SCHEDULE_TYPES = frozenset({"individual instruction", "coop placement"})
_TERM_SEASONS = ("Fall", "Spring", "Summer 1", "Summer 2", "Summer", "Winter")  # rating_checks.TERM_RE


def _season_group(season):
    """A term's season -> the season it's checked as: "Summer 1" -> "Summer", "Winter" -> "Spring"."""
    group = season.split()[0]
    return _PATTERN_SEASON.get(group, group)


_TERM_MATCH = "bt.season_group = ANY(%(groups)s) AND bt.year = %(year)s"
TERM_SQL = (
    "SELECT EXISTS (SELECT 1 FROM banner_course_instructors WHERE subject_course = %(code)s "
    "AND professor_slug = %(slug)s) "
    f"AND EXISTS (SELECT 1 FROM banner_terms bt WHERE {_TERM_MATCH} AND bt.instructors_source = 'banner') "
    "AND NOT EXISTS (SELECT 1 FROM banner_sections bs JOIN banner_terms bt ON bt.term_code = bs.term_code "
    f"WHERE bs.subject_course = %(code)s AND {_TERM_MATCH} AND (bt.instructors_source <> 'banner' OR ("
    f"lower(coalesce(bs.schedule_type, '')) NOT IN ({', '.join(repr(s) for s in sorted(NON_TEACHING_SCHEDULE_TYPES))}) "
    "AND NOT EXISTS (SELECT 1 FROM banner_section_instructors bsi "
    "WHERE bsi.term_code = bs.term_code AND bsi.crn = bs.crn)))) AS term_checkable, "
    "EXISTS (SELECT 1 FROM banner_sections bs "
    "JOIN banner_terms bt ON bt.term_code = bs.term_code "
    "JOIN banner_section_instructors bsi ON bsi.term_code = bs.term_code AND bsi.crn = bs.crn "
    "JOIN banner_course_instructors bci "
    "ON bsi.instructor_key = ANY(string_to_array(coalesce(bci.instructor_keys, bci.instructor_key), '|')) "
    "AND bci.subject_course = bs.subject_course "
    f"WHERE bs.subject_course = %(code)s AND bci.professor_slug = %(slug)s AND {_TERM_MATCH}) "
    "OR EXISTS (SELECT 1 FROM survey_ratings WHERE course_code = %(code)s AND professor_slug = %(slug)s "
    "AND term_label = ANY(%(labels)s) AND status = 'accepted' "
    "AND string_to_array(hold_reasons, ',') @> ARRAY['unverified_term']) AS term_taught"
)


def term_unverified(slug, code, term_label, query_one):
    """Banner can check the term and doesn't have the professor teaching the course in it.
    A gap in Banner's data (a term before it, a TBA section, a pair only RMP knows) never
    counts against the student."""
    season, _, year = term_label.rpartition(" ")
    seasons = [s for s in _TERM_SEASONS if _season_group(s) == _season_group(season)]
    row = query_one(TERM_SQL, {"code": code, "slug": slug, "year": int(year),
                               "groups": sorted({s.split()[0] for s in seasons}),
                               "labels": [f"{s} {year}" for s in seasons]})
    return bool(row and row["term_checkable"] and not row["term_taught"])


# The insert is a no-op when a pending row already exists: a partial unique index
# allows one pending row per name_key / code, so two racing submits share one row.
def pending_professor(name, department, query_one, write):
    """(id, created): reuse a pending row with the same name_key as professors use, else insert."""
    name_key = rmp_link_key(name)[0]
    new_id = str(uuid.uuid4())
    write("INSERT INTO survey_pending_professors (id, name, name_key, department) "
          "VALUES (%s, %s, %s, %s) ON CONFLICT (name_key) WHERE status = 'pending' DO NOTHING",
          (new_id, name, name_key, department))
    row = query_one(
        "SELECT id FROM survey_pending_professors WHERE name_key = %s AND status = 'pending'",
        (name_key,))
    return str(row["id"]), str(row["id"]) == new_id


def pending_course(code, name, query_one, write):
    """(id, created): reuse a pending row with the same code, else insert."""
    new_id = str(uuid.uuid4())
    write("INSERT INTO survey_pending_courses (id, code, name) VALUES (%s, %s, %s) "
          "ON CONFLICT (code) WHERE status = 'pending' DO NOTHING", (new_id, code, name))
    row = query_one(
        "SELECT id FROM survey_pending_courses WHERE code = %s AND status = 'pending'", (code,))
    return str(row["id"]), str(row["id"]) == new_id


def rating_key(clean, pending_professor_id, pending_course_id):
    """The four columns that, with the account, identify one rating."""
    return {
        "professor_slug": None if pending_professor_id else clean.get("professor_slug"),
        "pending_professor_id": pending_professor_id,
        "course_code": None if pending_course_id else clean.get("course_code"),
        "pending_course_id": pending_course_id,
    }


def _key_params(key):
    return tuple(key[c] for c in _KEY_COLUMNS)


def find_pending_professor(name, query_one):
    """The pending row a submit naming this professor would reuse, or None. Reads only."""
    row = query_one("SELECT id FROM survey_pending_professors WHERE name_key = %s AND status = 'pending'",
                    (rmp_link_key(name)[0],))
    return str(row["id"]) if row else None


def find_pending_course(code, query_one):
    """The pending row a submit with this new course would reuse, or None. Reads only."""
    row = query_one("SELECT id FROM survey_pending_courses WHERE code = %s AND status = 'pending'", (code,))
    return str(row["id"]) if row else None


def existing_rating(account_hash, key, query_one):
    return query_one(
        f"SELECT id, status, hold_reasons, comment, term_label FROM survey_ratings "
        f"WHERE account_hash = %s AND {_KEY_MATCH}",
        (account_hash, *_key_params(key)))


def device_seen(device_hash, query_one):
    """True when this device already has a rating, so its token isn't one a client made up."""
    return query_one("SELECT 1 FROM survey_ratings WHERE device_hash = %s LIMIT 1", (device_hash,)) is not None


def duplicate_comment(comment_hash, exclude_id, query_one):
    """True when another rating already carries this comment hash."""
    if comment_hash is None:
        return False
    row = query_one(
        "SELECT 1 FROM survey_ratings WHERE comment_hash = %s AND id IS DISTINCT FROM %s LIMIT 1",
        (comment_hash, exclude_id))
    return row is not None


def comment_rejected(comment_hash, query_one):
    """True when a reviewer rejected a rating carrying this comment (review_ratings.reject_rating),
    so the same text sent again waits for review instead of publishing on a model allow."""
    if comment_hash is None:
        return False
    return query_one("SELECT 1 FROM rating_flags WHERE kind = 'comment' AND value_hash = %s",
                     (comment_hash,)) is not None


def near_duplicate_ids(comment, key, exclude_id, query, now):
    """Ids of the professor's ratings from the last NEAR_DUPLICATE_DAYS whose comment
    is a near copy of this one, held and accepted alike. Any course: a template gets
    reused across a professor's courses. Short comments never match."""
    if len(rating_checks.normalize_comment(comment or "")) < rating_checks.MIN_DUPLICATE_CHARS:
        return []
    rows = query(
        f"SELECT id, comment FROM survey_ratings WHERE {_PROF_MATCH} AND created_at >= %s "
        "AND comment IS NOT NULL AND id IS DISTINCT FROM %s",
        (*_key_params(key)[:2], now - timedelta(days=NEAR_DUPLICATE_DAYS), exclude_id))
    mine = rating_checks.shingles(comment)
    return [str(r["id"]) for r in rows
            if rating_checks.shingle_similarity(mine, rating_checks.shingles(r["comment"]))
            >= rating_checks.NEAR_DUPLICATE]


def _add_reason(reason, condition, params, write):
    """Add `reason` to the held rows matching `condition` that don't list it. The
    agent's escalate predates the new reason, so it is cleared for a re-review; a
    reject stays, since only a human clears one. Doesn't bump updated_at, which the
    burst windows count."""
    write(
        "UPDATE survey_ratings SET hold_reasons = hold_reasons || %s, "
        "agent_decision = CASE WHEN agent_decision = 'reject' THEN agent_decision END, "
        "agent_reason = CASE WHEN agent_decision = 'reject' THEN agent_reason END, "
        "agent_reviewed_at = CASE WHEN agent_decision = 'reject' THEN agent_reviewed_at END "
        "WHERE status = 'held' AND hold_reasons IS NOT NULL "
        f"AND NOT (%s = ANY(string_to_array(hold_reasons, ','))) AND {condition}",
        ("," + reason, reason, *params))


# A match shares the new rating's device, or its IP or network when that isn't a shared one.
_LINKED = "(device_hash = %s OR (%s AND (ip_hash = %s OR ip_prefix_hash = %s)))"


def hold_matches(ids, reason, device_hash, ip_hash, prefix_hash, network_type, write):
    """Hold the accepted rows among `ids` linked to the new rating for `reason`, and add
    it to linked held rows that don't list it. An unlinked match stays up: otherwise
    anyone could hide a real review by reposting it. A row a reviewer approved keeps
    its hold_reasons, so `hold_reasons IS NULL` leaves approvals alone. All on one
    professor, whose page the route already drops, so there is nothing to return."""
    if not ids:
        return
    linked = (device_hash, network_type not in FLAG_EXEMPT_NETWORKS, ip_hash, prefix_hash)
    write(
        "UPDATE survey_ratings SET status = 'held', hold_reasons = %s "
        f"WHERE status = 'accepted' AND hold_reasons IS NULL AND id::text = ANY(%s) AND {_LINKED}",
        (reason, ids, *linked))
    _add_reason(reason, f"id::text = ANY(%s) AND {_LINKED}", (ids, *linked), write)


# The week's new-device ratings as count, sum and sum of squares. A row a reviewer
# approved keeps its hold_reasons, so it is left out and can't re-trip the check. The
# row being edited is left out too: the new rating replaces it.
_SKEW_WEEK_SQL = (
    "SELECT count(*) AS n, COALESCE(sum(rating), 0) AS total, "
    "COALESCE(sum(rating * rating), 0) AS squares FROM survey_ratings "
    f"WHERE {_PROF_MATCH} AND new_device = true AND created_at >= %s "
    "AND NOT (status = 'accepted' AND hold_reasons IS NOT NULL) AND id IS DISTINCT FROM %s")


def skew_week(key, rating, new_device, exclude_id, query_one, now):
    """True when the professor's last SKEW_DAYS of new-device ratings, with this one,
    are at least SKEW_MIN_RATINGS, average SKEW_DROP below the professor's
    blended mean (professors_catalog.avg_rating, so RMP carries it in the first
    weeks) and have a population stdev under SKEW_MAX_STDEV: a slow drip the
    hourly bursts miss. Approved rows don't count: a reviewer-approved week would
    otherwise re-trip on every later rating. A returning device, a pending
    professor and a professor with no prior make no check."""
    if not new_device or not key["professor_slug"]:
        return False
    week = query_one(_SKEW_WEEK_SQL, (*_key_params(key)[:2], now - timedelta(days=SKEW_DAYS), exclude_id))
    n = (week["n"] if week else 0) + 1
    if n < SKEW_MIN_RATINGS:
        return False
    prior = query_one("SELECT avg_rating FROM professors_catalog WHERE slug = %s", (key["professor_slug"],))
    if not prior or prior["avg_rating"] is None:
        return False
    # sum(bigint) is a Decimal and avg_rating a float, so convert before mixing them.
    total, squares = float(week["total"]) + rating, float(week["squares"]) + rating * rating
    mean = total / n
    variance = max(squares / n - mean * mean, 0)
    return prior["avg_rating"] - mean >= SKEW_DROP and variance ** 0.5 < SKEW_MAX_STDEV


def hold_skew_week(key, write, now):
    """Hold the professor's unreviewed new-device ratings from the last SKEW_DAYS
    for skew_week, and add it to held ones the agent could otherwise approve one by
    one on a soft flag, so it groups them. A row held for an escalate-only reason or
    carrying the agent's reject goes to a human anyway, so it stays out of the group.
    All on one professor, whose page the route already drops, so there is nothing
    to return."""
    condition = f"new_device = true AND created_at >= %s AND {_PROF_MATCH}"
    params = (now - timedelta(days=SKEW_DAYS), *_key_params(key)[:2])
    write(
        "UPDATE survey_ratings SET status = 'held', hold_reasons = 'skew_week' "
        f"WHERE status = 'accepted' AND hold_reasons IS NULL AND {condition}",
        params)
    _add_reason(
        "skew_week",
        f"{condition} AND string_to_array(hold_reasons, ',') <@ %s::text[] "
        "AND agent_decision IS DISTINCT FROM 'reject'",
        (*params, sorted(rating_checks.APPROVABLE | rating_checks.APPROVABLE_IF_VARIED)), write)


def _paced(row, hour, month, limit):
    """At least `limit` in the hour and PAIR_PACE_FACTOR times the 30-day mean hourly count."""
    return row[hour] >= limit and row[hour] >= PAIR_PACE_FACTOR * row[month] / 720


def burst_reasons(key, ip_hash, prefix_hash, network_type, query_one, now):
    """Which of the burst triggers, or burst_pause, this submission trips.

    burst_prof and burst_course count every device on every network: devices that
    rated something else first, invented course codes, and one course spread over
    many professors all get past the pair count. burst_prof_day has no pace factor,
    so a drip just under the hourly limit can't raise its own ceiling. Every window
    is on updated_at, so a wave of edits to old ratings counts like new ones.
    """
    hour_ago, month_ago = now - timedelta(hours=1), now - timedelta(days=30)
    kp = _key_params(key)
    reasons = []
    # One scan of the professor's month covers the pair, hourly and daily counts.
    prof = query_one(
        "SELECT count(*) FILTER (WHERE updated_at >= %s) AS hour, count(*) AS month, "
        "count(*) FILTER (WHERE updated_at >= %s) AS day, "
        f"count(*) FILTER (WHERE new_device = true AND updated_at >= %s AND {_COURSE_MATCH}) AS pair_hour, "
        f"count(*) FILTER (WHERE new_device = true AND {_COURSE_MATCH}) AS pair_month "
        f"FROM survey_ratings WHERE updated_at >= %s AND {_PROF_MATCH}",
        (hour_ago, now - timedelta(days=1), hour_ago, *kp[2:], *kp[2:], month_ago, *kp[:2]))
    course = query_one(
        "SELECT count(*) FILTER (WHERE updated_at >= %s) AS hour, count(*) AS month "
        f"FROM survey_ratings WHERE updated_at >= %s AND {_COURSE_MATCH}",
        (hour_ago, month_ago, *kp[2:]))
    if prof and _paced(prof, "pair_hour", "pair_month", PAIR_BURST):
        reasons.append("burst_pair")
    if prof and _paced(prof, "hour", "month", PROF_BURST):
        reasons.append("burst_prof")
    if course and _paced(course, "hour", "month", COURSE_BURST):
        reasons.append("burst_course")
    if prof and prof["day"] >= PROF_DAY_BURST:
        reasons.append("burst_prof_day")
    if query_one(_PAUSE_SQL, (now - timedelta(hours=BURST_PAUSE_HOURS), *kp, *kp[:2], *kp[2:])):
        reasons.append("burst_pause")
    if network_type not in _NO_NETWORK_BURST:
        for reason, column, value, limit in (
            ("burst_ip", "ip_hash", ip_hash, IP_BURST),
            ("burst_prefix", "ip_prefix_hash", prefix_hash, PREFIX_BURST),
        ):
            if value is None:
                continue
            row = query_one(
                f"SELECT count(*) AS cnt FROM survey_ratings WHERE {column} = %s AND updated_at >= %s",
                (value, hour_ago))
            if row and row["cnt"] >= limit:
                reasons.append(reason)
    return reasons


def hold_burst(reasons, key, ip_hash, prefix_hash, write, now):
    """Hold the accepted rows in each tripped trigger's window (a day for
    burst_prof_day, else the last hour) that match it; return the professor
    slugs of the rows it held, whose pages must drop them.

    burst_pair holds only new-device rows, the ones burst_reasons counts. A row a
    reviewer approved keeps its hold_reasons, so `hold_reasons IS NULL` leaves
    approvals alone. burst_ip and burst_prefix hold rows for any professor.
    burst_pause holds only the new rating, so it isn't listed here.
    """
    kp = _key_params(key)
    where = {
        "burst_pair": (f"new_device = true AND {_KEY_MATCH}", kp),
        "burst_prof": (_PROF_MATCH, kp[:2]),
        "burst_prof_day": (_PROF_MATCH, kp[:2]),
        "burst_course": (_COURSE_MATCH, kp[2:]),
        "burst_ip": ("ip_hash = %s", (ip_hash,)),
        "burst_prefix": ("ip_prefix_hash = %s", (prefix_hash,)),
    }
    held = set()
    for reason in _BURST_REASONS:
        if reason not in reasons:
            continue
        condition, params = where[reason]
        since = now - (timedelta(days=1) if reason == "burst_prof_day" else timedelta(hours=1))
        rows = write(
            "UPDATE survey_ratings SET status = 'held', hold_reasons = %s "
            "WHERE status = 'accepted' AND hold_reasons IS NULL AND updated_at >= %s "
            f"AND {condition} RETURNING professor_slug",
            (reason, since, *params))
        held.update(r["professor_slug"] for r in rows or () if r["professor_slug"])
    return held


# The conflict target (account_hash + the four key columns) is never updated;
# status has its own held-stays-held rule below, and a clean resubmit keeps the
# row's hold_reasons, so a reviewer's approval stays out of the burst and surge
# counts. new_device keeps its first value, so an edit can't take a row out of
# the burst_pair count. device_hash and ip_hash take the editing browser's, so a
# reviewer's abuse flag lands on the device that sent the edit. A comment keeps
# its status (approved by the model or a reviewer, or still waiting) while its
# text is unchanged. New or edited text on a
# row that already exists waits for review and is never queued, whatever the route
# sent: the route's read of the row can be stale when two first submits race, and
# text on an existing rating never publishes itself. The CHECK_COLUMNS follow
# the text the same way: unchanged text keeps its check, even one moderate_queue.py
# recorded after the route read the row. A page still on the form from before the
# difficulty question sends none, so an edit from it keeps the stored difficulty
# (temporary, see rating_checks.validate_submission). Likewise an edit by a rater
# who has since opted out or deleted their profile sends no rater_level: opting
# out stops new copies but keeps the stored level and year. An edit that does send
# one replaces both, so a student who switched to grad student drops the old year.
_INSERT_COLUMNS = tuple(c for c in RATING_COLUMNS if c != "id")
_SET_COLUMNS = tuple(
    c for c in _INSERT_COLUMNS
    if c not in ("status", "hold_reasons", "comment_status", "new_device", "difficulty",
                 "account_hash", "rater_level", "rater_grad_year", *_KEY_COLUMNS, *CHECK_COLUMNS))
_UPSERT_SQL = (
    f"INSERT INTO survey_ratings (id, {', '.join(_INSERT_COLUMNS)}) "
    f"VALUES (%s, {', '.join(['%s'] * len(_INSERT_COLUMNS))}) "
    "ON CONFLICT (account_hash, professor_slug, pending_professor_id, course_code, "
    "pending_course_id) WHERE account_hash IS NOT NULL DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _SET_COLUMNS)
    + ", status = CASE WHEN survey_ratings.status = 'held' THEN 'held' ELSE EXCLUDED.status END"
    ", hold_reasons = COALESCE(EXCLUDED.hold_reasons, survey_ratings.hold_reasons)"
    ", comment_status = CASE WHEN EXCLUDED.comment IS NULL THEN NULL "
    "WHEN EXCLUDED.comment = survey_ratings.comment THEN survey_ratings.comment_status "
    "ELSE 'pending' END"
    + "".join(f", {c} = CASE WHEN EXCLUDED.comment IS NOT DISTINCT FROM survey_ratings.comment "
              f"THEN survey_ratings.{c} ELSE {'NULL' if c == 'comment_next_check_at' else 'EXCLUDED.' + c} END"
              for c in CHECK_COLUMNS)
    + ", difficulty = COALESCE(EXCLUDED.difficulty, survey_ratings.difficulty)"
    ", rater_level = CASE WHEN EXCLUDED.rater_level IS NOT NULL THEN EXCLUDED.rater_level ELSE survey_ratings.rater_level END"
    ", rater_grad_year = CASE WHEN EXCLUDED.rater_level IS NOT NULL THEN EXCLUDED.rater_grad_year ELSE survey_ratings.rater_grad_year END"
    ", updated_at = now()"
)


def save_rating(row, existing, write, publish=False):
    """Insert or replace this account's rating in one statement; return its id.

    The unique index on (account, key) is the conflict target, so two racing
    submits still leave one row, and a held row stays held. A new rating's comment
    is approved when `publish` (the route's call: a Groq allow, see server.rate_submit),
    and pending for review otherwise, whatever row["comment_status"] says. Text saved
    onto an existing rating always waits for review, even with `publish`: otherwise a
    comment a reviewer took down could be sent again, or a flagged one edited until
    the model allows it. An approved comment on a held rating shows only once the rating is
    accepted, since the page reads accepted rows only. A resubmit adds the new hold
    reasons to the old ones, or keeps the old ones when it has none.
    """
    if existing and existing["hold_reasons"] and row["hold_reasons"]:
        old = existing["hold_reasons"].split(",")
        row = {**row, "hold_reasons": ",".join(
            old + [r for r in row["hold_reasons"].split(",") if r not in old])}
    status = "approved" if publish and not existing else "pending"
    row = {**row, "comment_status": status if row["comment"] else None}
    new_id = str(uuid.uuid4())
    write(_UPSERT_SQL, (new_id, *(row[c] for c in _INSERT_COLUMNS)))
    return existing["id"] if existing else new_id


def professor_context(slug, account_hash, query):
    """The form's course step: this account's earlier answers per rated course.

    A course still awaiting review comes back as `pending`, so the form resends it
    as a new course and the submit reuses its pending row instead of adding a rating.
    """
    if account_hash is None:
        return {"ratedCourses": []}
    rows = query(
        "SELECT COALESCE(r.course_code, pc.code) AS code, COALESCE(c.name, pc.name) AS name, "
        "r.course_code IS NULL AS pending, r.term_label, r.rating, r.difficulty, r.hours, r.grade, r.comment "
        "FROM survey_ratings r LEFT JOIN course_catalog c ON c.code = r.course_code "
        "LEFT JOIN survey_pending_courses pc ON pc.id = r.pending_course_id AND pc.status = 'pending' "
        "WHERE r.account_hash = %s AND r.professor_slug = %s "
        "AND (r.course_code IS NOT NULL OR pc.id IS NOT NULL) "
        "ORDER BY code", (account_hash, slug))
    return {"ratedCourses": [
        {"code": r["code"], "name": r["name"], "pending": r["pending"], "term": r["term_label"],
         "rating": r["rating"], "difficulty": r["difficulty"], "hours": r["hours"], "grade": r["grade"],
         "comment": r["comment"] or ""} for r in rows]}


def flagged(device_hash, ip_hash, network_type, query_one, now):
    """Whether a reviewer flagged this device (for good) or this IP (for IP_HASH_DAYS,
    never on a shared network: campus, relay or mobile)."""
    sql = "SELECT 1 FROM rating_flags WHERE (kind = 'device' AND value_hash = %s)"
    params = [device_hash]
    if ip_hash and network_type not in FLAG_EXEMPT_NETWORKS:
        sql += " OR (kind = 'ip' AND value_hash = %s AND created_at >= %s)"
        params += [ip_hash, now - timedelta(days=IP_HASH_DAYS)]
    return query_one(sql + " LIMIT 1", tuple(params)) is not None


def purge_ip_hashes(write, now):
    """Clear IP and prefix hashes, and IP flags, once they are older than IP_HASH_DAYS. The
    model-call log loses its IP, account and device hashes on the same schedule."""
    cutoff = now - timedelta(days=IP_HASH_DAYS)
    write("UPDATE survey_ratings SET ip_hash = NULL, ip_prefix_hash = NULL "
          "WHERE created_at < %s AND ip_hash IS NOT NULL", (cutoff,))
    write("DELETE FROM rating_flags WHERE kind = 'ip' AND created_at < %s", (cutoff,))
    # The model-call log keeps the account and device hashes only as long as it keeps the IP
    # hash. Its device budget looks back one day, so clearing the device hash costs nothing.
    write("UPDATE moderation_calls SET ip_hash = NULL, account_hash = NULL, device_hash = NULL "
          "WHERE called_at < %s AND (ip_hash IS NOT NULL OR account_hash IS NOT NULL "
          "OR device_hash IS NOT NULL)", (cutoff,))


def moderation_budget_left(device_hash, ip_hash, shared, query_one, now, account_hash=None):
    """True while this sender's submits made fewer model calls in the last day than
    DEVICE_MODERATION_BUDGET, fewer than ACCOUNT_MODERATION_BUDGET from its account,
    and fewer than IP_MODERATION_BUDGET from its IP, or on a shared network fewer than
    SHARED_MODERATION_BUDGET from all of them. The account count is what stops one
    student on a shared network from spending everyone's budget by making up a new
    device token for each submit."""
    row = query_one(
        "SELECT count(*) FILTER (WHERE device_hash = %s) AS device, "
        "count(*) FILTER (WHERE ip_hash = %s) AS ip, count(*) FILTER (WHERE account_hash = %s) AS account, "
        "count(*) FILTER (WHERE shared_network) AS shared "
        "FROM moderation_calls WHERE source = 'submit' AND called_at >= %s",
        (device_hash, ip_hash, account_hash, now - timedelta(days=1)))
    if not row:
        return True
    if row["device"] >= DEVICE_MODERATION_BUDGET or (row.get("account") or 0) >= ACCOUNT_MODERATION_BUDGET:
        return False
    if shared:
        return row["shared"] < SHARED_MODERATION_BUDGET
    return row["ip"] < IP_MODERATION_BUDGET


def record_moderation_call(source, outcome, device_hash, ip_hash, shared, write, now, tokens=None,
                           account_hash=None):
    """One row per model attempt, failures included: no comment text or rating id.
    account_hash is the submitting account's keyed hash (None for queue calls)."""
    write("INSERT INTO moderation_calls (id, called_at, source, outcome, device_hash, ip_hash, shared_network, tokens, "
          "account_hash) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
          (str(uuid.uuid4()), now, source, outcome, device_hash, ip_hash, shared, tokens, account_hash))
