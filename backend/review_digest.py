"""Daily email to ratings@ with the review queue, the day's ratings, failed submits, comment checks and Resend and Groq usage.

    python review_digest.py            # send
    python review_digest.py --dry-run  # print the text, write the HTML to the temp dir, send nothing

Runs from .github/workflows/review-digest.yml. HTML plus a text part, always sent, twice a day:
that fits Resend's free 100/day next to the feedback caps and usage alerts (see
FEEDBACK_DAILY_LIMIT in server.py). Counts, names, course codes, hold reasons and rating ids
only: no comments, agent reasons, hashes or network data. Reads ORACLE_DATABASE_URL and
RESEND_API_KEY. The Resend meters count email_sends (see notify.RECORD_SEND) by UTC day and month.
"""

import argparse
import math
import re
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape

import digest_html as dh
import notify
from review_agent import decision_of, group_held
from rag.chat_throttle import CLASSIFIER_REQUESTS_SQL
from pipeline.db import connect, fetch_all

_REASONS = {
    "unverified_pair": "course not taught per Banner", "unverified_term": "wrong term per Banner",
    "too_fast": "filled in too fast", "no_timer": "no form timer", "stale": "form left open too long",
    "datacenter": "sent from a data center", "skew_week": "unusual week for this professor",
    "duplicate_comment": "copied comment", "near_duplicate": "copied comment",
    "moderation_block": "comment blocked by the checker", "silent_hold": "device held after an abuse reject",
}
_FAILURES = {
    "invalid": "form didn't validate", "captcha_missing": "no CAPTCHA token", "captcha_failed": "CAPTCHA failed",
    "captcha_down": "CAPTCHA unavailable", "unknown_professor": "unknown professor",
    "unknown_course": "unknown course, no name given", "rule_block": "comment caught by the rules",
    "captcha_unconfigured": "CAPTCHA not set up (TURNSTILE_SECRET_KEY)",
    "signed_out": "not signed in", "rate_limited": "rate limited", "error": "server error", "error_after_save": "server error after saving",
}
_RATE_NOTE = ("Groq bars cover the last 24 hours, and each shows whichever of requests or tokens is "
              "closer to its limit. Bars turn amber at 50% and red at 80%.")


def _plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _short(row):
    return str(row["id"])[:8]


def course_label(code):
    if not code:
        return "-"
    m = re.fullmatch(r"([A-Za-z]+)(\d.*)", code)
    return f"{m[1]} {m[2]}" if m else code


def reason_label(code):
    return "rating burst" if code.startswith("burst_") else _REASONS.get(code, code)


def fmt(n):
    if n < 10_000:
        return f"{n:,}"
    if round(n / 1000) < 1000:
        return f"{round(n / 1000)}K"
    return f"{n / 1_000_000:.1f}".removesuffix(".0") + "M"


def groq_meter(label, requests, tokens, request_limit, token_limit):
    if tokens * request_limit > requests * token_limit:
        return {"label": label, "used": tokens, "limit": token_limit, "unit": "tokens"}
    return {"label": label, "used": requests, "limit": request_limit, "unit": "requests"}


def _name(slug, names):
    return "a new professor" if slug is None else (names or {}).get(slug, slug)


def _span(group):
    seconds = (group[-1]["created_at"] - group[0]["created_at"]).total_seconds()
    minutes = max(1, math.ceil(seconds / 60))
    if minutes < 120:
        return _plural(minutes, "minute")
    hours = math.ceil(seconds / 3600)
    return _plural(hours, "hour") if hours < 48 else _plural(math.ceil(seconds / 86400), "day")


def _attacks(held, names):
    out = []
    for g in group_held([r for r in held if decision_of(r) == "reject"]):
        g = sorted(g, key=lambda r: r["created_at"])
        courses = ", ".join(sorted({course_label(r["course_code"]) for r in g}))
        sentence = (f"{_plural(len(g), 'rating')} for {_name(g[0]['professor_slug'], names)} in {courses}, "
                    f"all within {_span(g)}.")
        out.append((sentence, "python review_ratings.py reject-rating --abuse " + " ".join(_short(r) for r in g)))
    return out


def _short_rows(approved, course_merges, professor_merges, aliases, names):
    items = [(f"Agent approved: {_name(r['professor_slug'], names)}, {course_label(r['course_code'])}", _short(r))
             for r in approved]
    items += [(f"Merged {course_label(m['code'])} into {course_label(m['resolved_code'])}",
               _plural(m["n"], "rating")) for m in course_merges]
    items += [(f"Merged a new professor into {_name(m['resolved_slug'], names)}",
               _plural(m["n"], "rating") + (f", {m['held']} held" if m.get("held") else ""))
              for m in professor_merges]
    items += [(f'Nickname "{a["alias_key"]}" for {_name(a["slug"], names)}', f"#{a['id']}") for a in aliases]
    return items


def _meter_shown(m):
    return f"{fmt(m['used'])} / {fmt(m['limit'])}" + (f" {m['unit']}" if m["unit"] else "")


def _limits_in_subject(meters):
    hot = sorted(((dh.pct(m["used"], m["limit"]), m["label"]) for m in meters),
                 key=lambda p: -p[0])
    parts = [f"{label} at {p}%" for p, label in hot if p >= 50]
    return ", ".join(parts) or "limits OK"


def _count_label(n, word):
    return word if n == 1 else word + "s"


def build_digest(held, approved, pending_professors, pending_courses, now, course_merges=(), professor_merges=(),
                 aliases=(), pending_comments=0,
                 names=None, ratings=None, meters=None, failures=(), checker=None):
    """(subject, text, html). Pure."""
    ratings = ratings or {"new": 0, "live": 0, "held": 0, "rejected": 0, "live_all": 0, "comments_all": 0,
                          "devices": 0, "new_devices": 0, "top_professors": [], "top_courses": [],
                          "days": [(0, 0)] * 14}
    meters = [m for m in (meters or []) if m.get("limit")]
    waiting = len(held) + pending_comments + pending_professors + pending_courses + len(aliases)
    subject = (f"[RateMyHusky] {f'{waiting} to review' if waiting else 'Nothing to review'}, "
               f"{_plural(ratings['new'], 'new rating')}, {_limits_in_subject(meters)}")
    now = now.astimezone(timezone.utc)
    dateline = f"{now:%A}, {now:%b} {now.day}. Covers the last 24 hours."

    reasons = Counter(label for r in held
                      for label in {reason_label(x) for x in (r["hold_reasons"] or "").split(",") if x})
    reason_items = [(k, str(v)) for k, v in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))]
    attacks = _attacks(held, names)
    short = _short_rows(approved, course_merges, professor_merges, aliases, names)
    tile_items = [(len(held), "held"), (pending_comments, _count_label(pending_comments, "comment")),
                  (pending_professors, _count_label(pending_professors, "professor")),
                  (pending_courses, _count_label(pending_courses, "course")),
                  (len(aliases), _count_label(len(aliases), "nickname"))]

    since = now - timedelta(days=1)
    decided = Counter(decision_of(r) for r in held)
    recent = Counter(decision_of(r) for r in held if (r.get("agent_reviewed_at") or datetime.min.replace(tzinfo=timezone.utc)) >= since)
    # (count, label, bar color, legend color)
    agent_parts = [(len(approved), "approved", dh.GREEN, dh.GREEN), (recent["reject"], "reject", dh.RED, dh.RED),
                   (recent["escalate"], "escalated", dh.AMBER, dh.AMBER_TEXT), (decided[None], "pending", "#cfcfd6", "#888")]
    checked = len(approved) + recent["reject"] + recent["escalate"]
    merges = len(course_merges) + len(professor_merges)
    agent_line = (f"Checked {_plural(checked, 'held rating')}"
                  + (f" and made {_plural(merges, 'merge')}" if merges else "") + ".")
    nums = [("New ratings", ratings["new"], "new", "#222"), ("Live ratings", ratings["live"], "live", dh.GREEN),
            ("Held ratings", ratings["held"], "held", dh.AMBER_TEXT),
            ("Blocked at submit", ratings["rejected"], "blocked", "#999")]
    totals = [("Devices that rated", f"{ratings['devices']:,}"), ("New devices", f"{ratings['new_devices']:,}"),
              ("Live ratings, all time", f"{ratings['live_all']:,}"),
              ("Comments showing, all time", f"{ratings['comments_all']:,}")]
    failure_items = [(_FAILURES.get(k, k), str(n)) for k, n in failures]
    failure_title = f"Failed submissions: {sum(n for _, n in failures)}"
    top = [("Most rated professors", [(_name(slug, names), str(n)) for slug, n in ratings["top_professors"]]),
           ("Most rated courses", [(course_label(code), str(n)) for code, n in ratings["top_courses"]])]
    checker_items = [] if checker is None else [
        ("Passed", str(checker["allow"])), ("Flagged for a reviewer", str(checker["review"])),
        ("Blocked", str(checker["block"])), ("Check failed", str(checker["unavailable"])),
        ("Not checked yet", str(checker["waiting"])), ("Failed 3+ checks", str(checker["stuck"]))]

    needs = dh.tiles(tile_items) + dh.rows(reason_items, "Why they're waiting")
    if attacks:
        body = "".join(f"<div>{escape(s)}</div>{dh.command(c)}" for s, c in attacks)
        needs += dh.callout(f"Reject {_plural(len(attacks), 'attack')}", body)
    needs += dh.rows(short)
    if aliases:
        needs += dh.command("python review_ratings.py approve-alias ID")
    ratings_html = (
        f'<table {dh._TABLE}><tr valign="bottom"><td class="col" width="52%">'
        f'{dh.numbers([(n, short_label, c) for _, n, short_label, c in nums])}</td>'
        f'<td class="col col-chart" width="48%" style="padding-left:16px;">{dh.day_bars(ratings["days"])}</td>'
        f"</tr></table>" + dh.rows(failure_items, failure_title) + dh.rows(totals)
        + "".join(dh.rows(items, title) for title, items in top))
    agent_html = (f'<div style="font-size:12px;color:#444;margin-bottom:8px;">{escape(agent_line)}</div>'
                  + dh.stacked_bar([(n, bar) for n, _, bar, _ in agent_parts])
                  + dh.legend([(n, label, legend) for n, label, _, legend in agent_parts]))
    sections = (dh.section("Needs you", needs, first=True) + dh.section("Ratings", ratings_html)
                + dh.section("Review agent", agent_html))
    if checker_items:
        sections += dh.section("Comment checker", dh.rows(checker_items))
    if meters:
        meter_rows = "".join(dh.meter(m["label"], m["used"], m["limit"], _meter_shown(m)) for m in meters)
        sections += dh.section(
            "Usage limits",
            f'<table {dh._TABLE} style="font-size:12px;color:#444;">{meter_rows}</table>'
            f'<div style="font-size:11px;color:#999;margin-top:8px;line-height:1.5;">{_RATE_NOTE}</div>')
    footer = (f'Full queue: <span style="font-family:{dh._MONO};">python review_ratings.py list</span><br>'
              "No comment text, hashes or network data in this email.")
    html = dh.page(subject, dateline, sections, footer)

    text = [dateline, "", "Needs you"] + [f"{label.capitalize()}: {n}" for n, label in tile_items]
    if reason_items:
        text += ["", "Why they're waiting"] + [f"{k}: {v}" for k, v in reason_items]
    if attacks:
        text += ["", f"Reject {_plural(len(attacks), 'attack')}"] + [line for pair in attacks for line in pair]
    if short:
        text += [""] + [f"{label}: {value}" for label, value in short]
    if aliases:
        text += ["", "python review_ratings.py approve-alias ID"]
    text += ["", "Ratings"] + [f"{label}: {n}" for label, n, _, _ in nums]
    if failure_items:
        text += ["", failure_title] + [f"{k}: {v}" for k, v in failure_items]
    text += [""] + [f"{k}: {v}" for k, v in totals]
    for title, items in top:
        if items:
            text += ["", title] + [f"{k}: {v}" for k, v in items]
    text += ["", "Review agent", agent_line] + [f"{label}: {n}" for n, label, _, _ in agent_parts]
    if checker_items:
        text += ["", "Comment checker"] + [f"{k}: {v}" for k, v in checker_items]
    if meters:
        text += ["", "Usage limits"] + [f"{m['label']}: {_meter_shown(m)}" for m in meters]
    text += ["", "Full queue: python review_ratings.py list", "No comment text, hashes or network data in this email."]
    return subject, "\n".join(text), html

RESEND_LIMITS = (100, 3000)  # free plan: emails per UTC day, per month
CHECKER_LIMITS = (100, 200_000)  # Groq free plan, requests and tokens a day (since 2026-12-14)
AGENT_LIMITS_PER_KEY = (100, 200_000)
# The last 24 hours. For the agent that is the run before this digest and the one 12 hours earlier, plus
# the one before that when cron fired later yesterday: those tokens were spent in the window too.
_DAY = "now() - interval '1 day'"


def rating_stats(conn, now):
    """The `ratings` dict of build_digest: last-24-hour counts, all-time totals, 14 UTC days of (live, held)."""
    (row,) = fetch_all(conn, f"""
        SELECT count(*) FILTER (WHERE created_at >= {_DAY}) AS new,
               count(*) FILTER (WHERE created_at >= {_DAY} AND status = 'accepted') AS live,
               count(*) FILTER (WHERE created_at >= {_DAY} AND status = 'held') AS held,
               (SELECT count(*) FROM moderation_calls
                WHERE called_at >= {_DAY} AND source = 'submit' AND outcome = 'block') AS rejected,
               count(DISTINCT device_hash) FILTER (WHERE created_at >= {_DAY}) AS devices,
               count(DISTINCT device_hash) FILTER (WHERE created_at >= {_DAY} AND new_device) AS new_devices,
               count(*) FILTER (WHERE status = 'accepted') AS live_all,
               count(*) FILTER (WHERE status = 'accepted' AND comment_status = 'approved') AS comments_all
        FROM survey_ratings""")
    today = now.astimezone(timezone.utc).date()
    first = today - timedelta(days=13)
    by_day = {r["day"]: (r["live"], r["held"]) for r in fetch_all(conn, """
        SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
               count(*) FILTER (WHERE status = 'accepted') AS live, count(*) FILTER (WHERE status = 'held') AS held
        FROM survey_ratings WHERE created_at >= %s GROUP BY 1""",
        (datetime.combine(first, datetime.min.time(), timezone.utc),))}
    # Pending professors share a NULL slug, so they'd read as one professor: left out. Live ratings only,
    # so a held burst on one professor doesn't top the list.
    top = {col: [(r["key"], int(r["n"])) for r in fetch_all(
        conn, f"SELECT {col} AS key, count(*) AS n FROM survey_ratings WHERE created_at >= {_DAY} "
              f"AND status = 'accepted' AND {col} IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1 LIMIT 3")]
           for col in ("professor_slug", "course_code")}
    return {**{k: int(v) for k, v in row.items()},
            "top_professors": top["professor_slug"], "top_courses": top["course_code"],
            "days": [by_day.get(first + timedelta(days=i), (0, 0)) for i in range(14)]}


def failure_counts(conn):
    """The `failures` list of build_digest: (reason, n), most first. Only whole hours, the 24 before
    this one, so a run that fires late still covers a full day."""
    return [(r["reason"], int(r["n"])) for r in fetch_all(conn, """
        SELECT reason, sum(n) AS n FROM rating_failures
        WHERE hour >= date_trunc('hour', now()) - interval '1 day' AND hour < date_trunc('hour', now())
        GROUP BY reason ORDER BY n DESC, reason""")]


def checker_stats(conn):
    """The `checker` dict of build_digest: the last day's check outcomes, submit and queue alike,
    and the comments moderate_queue.py will still check. Duplicates and bursts are never queued
    (rating_checks.comment_check_fields), so they wait for a reviewer, not here."""
    (calls,) = fetch_all(conn, f"""
        SELECT count(*) FILTER (WHERE outcome = 'allow') AS allow, count(*) FILTER (WHERE outcome = 'review') AS review,
               count(*) FILTER (WHERE outcome = 'block') AS block,
               count(*) FILTER (WHERE outcome = 'unavailable') AS unavailable
        FROM moderation_calls WHERE called_at >= {_DAY}""")
    (queue,) = fetch_all(conn, """
        SELECT count(*) AS waiting, count(*) FILTER (WHERE comment_check_attempts >= 3) AS stuck FROM survey_ratings
        WHERE comment_status = 'pending' AND comment_check = 'unchecked' AND comment_next_check_at IS NOT NULL""")
    return {k: int(v) for k, v in {**calls, **queue}.items()}


def usage_meters(conn):
    """The `meters` list of build_digest."""
    (sends,) = fetch_all(conn, "SELECT count(*) FILTER (WHERE sent_at >= date_trunc('day', now(), 'UTC')) AS day, "
                               "count(*) AS month FROM email_sends WHERE sent_at >= date_trunc('month', now(), 'UTC')")
    meters = [{"label": "Resend today", "used": int(sends["day"]), "limit": RESEND_LIMITS[0], "unit": ""},
              {"label": "Resend month", "used": int(sends["month"]), "limit": RESEND_LIMITS[1], "unit": ""}]
    (agent,) = fetch_all(conn, f"""
        SELECT (SELECT COALESCE(sum(requests), 0) FROM review_agent_runs WHERE ran_at >= {_DAY})
                 + (SELECT {CLASSIFIER_REQUESTS_SQL} FROM ask_log WHERE created_at >= {_DAY}) AS requests,
               (SELECT COALESCE(sum(tokens), 0) FROM review_agent_runs WHERE ran_at >= {_DAY})
                 + (SELECT COALESCE(sum(tokens_used), 0) FROM ask_log WHERE created_at >= {_DAY}) AS tokens,
               (SELECT keys FROM review_agent_runs WHERE keys > 0 ORDER BY ran_at DESC LIMIT 1) AS keys""")
    # The agent step records its keys just before the digest, so 1 only before any run has had a key.
    keys = int(agent["keys"] or 1)
    # Chat and the agent share the groq1..N keys, so they share one bar. Requests are gpt-oss-20b's, the
    # model whose 100 a day run out first: the agent's calls, and an Ask question's classifier and, when it
    # paid for a synth, its conduct check (chat_throttle.CLASSIFIER_REQUESTS_SQL).
    meters.append(groq_meter("Groq chat + agent", int(agent["requests"]), int(agent["tokens"]),
                             AGENT_LIMITS_PER_KEY[0] * keys, AGENT_LIMITS_PER_KEY[1] * keys))
    # Only Groq replies carry tokens: OpenAI-fallback calls and failed attempts used none of Groq's quota.
    (checker,) = fetch_all(conn, f"SELECT count(*) AS requests, COALESCE(sum(tokens), 0) AS tokens "
                                 f"FROM moderation_calls WHERE called_at >= {_DAY} AND tokens IS NOT NULL")
    meters.append(groq_meter("Groq checker", int(checker["requests"]), int(checker["tokens"]), *CHECKER_LIMITS))
    return meters


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    conn = connect()
    try:
        cols = ("id::text AS id, professor_slug, pending_professor_id::text AS pending_professor_id, "
                "course_code, hold_reasons, agent_decision, agent_reviewed_at, updated_at, created_at")
        held = fetch_all(conn, f"SELECT {cols} FROM survey_ratings WHERE status = 'held'")
        approved = fetch_all(conn, f"SELECT {cols} FROM survey_ratings WHERE status = 'accepted' "
                                   "AND agent_decision = 'approve' AND agent_reviewed_at >= now() - interval '1 day' "
                                   "ORDER BY agent_reviewed_at")
        comments = fetch_all(conn, "SELECT count(*) AS n "
                                   "FROM survey_ratings WHERE comment_status = 'pending'")
        professors = fetch_all(conn, "SELECT count(*) AS n FROM survey_pending_professors WHERE status = 'pending'")
        courses = fetch_all(conn, "SELECT count(*) AS n FROM survey_pending_courses WHERE status = 'pending'")
        # The merge's reason ends "; N rating(s)": moving the ratings cleared their link to the course.
        merges = fetch_all(conn, "SELECT code, resolved_code, COALESCE(substring(agent_reason from '([0-9]+) rating')::int, 0) "
                                 "AS n FROM survey_pending_courses WHERE status = 'merged' AND agent_decision = 'merge' "
                                 "AND agent_reviewed_at >= now() - interval '1 day' ORDER BY agent_reviewed_at")
        # A professor merge's reason ends "; N rating(s), M held": M are held as unverified_pair.
        prof_merges = fetch_all(conn, "SELECT id::text AS id, resolved_slug, COALESCE(substring(agent_reason from '([0-9]+) rating')::int, 0) "
                                      "AS n, COALESCE(substring(agent_reason from '([0-9]+) held')::int, 0) AS held "
                                      "FROM survey_pending_professors WHERE status = 'merged' AND agent_decision = 'merge' "
                                      "AND agent_reviewed_at >= now() - interval '1 day' ORDER BY agent_reviewed_at")
        aliases = fetch_all(conn, "SELECT id, alias_key, slug, source FROM professor_aliases "
                                  "WHERE status = 'pending' ORDER BY id")
        now = now or datetime.now(timezone.utc)
        ratings = rating_stats(conn, now)
        slugs = sorted({r["professor_slug"] for r in (*held, *approved) if r["professor_slug"]}
                       | {slug for slug, _ in ratings["top_professors"]}
                       | {m["resolved_slug"] for m in prof_merges if m["resolved_slug"]}
                       | {a["slug"] for a in aliases if a["slug"]})
        names = {r["slug"]: r["name"] for r in fetch_all(
            conn, "SELECT slug, name FROM professors WHERE slug = ANY(%s)", (slugs,))}
        meters = usage_meters(conn)
        subject, text, html = build_digest(held, approved, professors[0]["n"], courses[0]["n"], now, merges,
                                           prof_merges, aliases, pending_comments=comments[0]["n"],
                                           names=names, ratings=ratings, meters=meters,
                                           failures=failure_counts(conn), checker=checker_stats(conn))
        if args.dry_run:
            path = os.path.join(tempfile.gettempdir(), "review-digest.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"{subject}\n\n{text}\n\nHTML preview: {path}")
            return 0
        if not notify.send_team_email(subject, text, to=notify.DIGEST_EMAIL, html=html):
            return 1
        try:
            with conn.cursor() as cur:
                cur.execute(notify.RECORD_SEND)
            conn.commit()
        except Exception as e:
            # Best-effort: the email already went out, and a failed run invites a rerun that sends it again.
            print(f"[review_digest] send not recorded: {type(e).__name__}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
