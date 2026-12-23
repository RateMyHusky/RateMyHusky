import sys, argparse, threading, time
from datetime import datetime, timezone, timedelta

# 40 = gpt-oss-20b's 100 requests a day per key (Groq's free plan since 2026-12-14) / 2: an
# answered question makes two 20b calls, the classifier and the conduct check. The synth
# (gpt-oss-120b, metered apart) needs only 40 of its 100 requests and ~100K of its 200K tokens
# a day at ~2500 tokens a question. It was 80, the 120b token ceiling, when every model
# allowed 1,000 requests a day. Classifier-only replies (cached, out of scope, ambiguous...)
# and the review agent spend 20b too, more than the 20 a key this leaves (~1.25
# classifier-only replies per answer in Dec 2026), so classifier_budget_hit below caps 20b
# requests themselves, before the classifier runs.
PER_KEY_DAILY = 40
SAFE_THRESHOLD = 0.85
CONSTRAINED_SESSION_CAP = 3
# Applies at all times, so a handful of accounts can't spend the shared daily
# budget before the 85% threshold switches the tighter cap on.
SESSION_DAILY_CAP = 20

# Rows that paid for a synth call. An answer that fails output validation, or whose conduct
# check could not run, cost the same synth tokens as one that passed, so all count toward
# the daily budget.
SYNTH_STATUSES = ("ok", "validation_failed", "conduct_error")

# gpt-oss-20b requests a day per key, and the most the review agent makes in a day
# (review_agent.MAX_CALLS a run, two runs in review-digest.yml), kept free for it.
CLASSIFIER_RPD_PER_KEY = 100
AGENT_DAILY_REQUESTS = 40
# An ask_log row's gpt-oss-20b requests: the classifier on every row that reached it (the
# only rows with tokens), plus the conduct check on each of those that paid for a synth.
# That over-counts a validation_failed the word list caught before the conduct check, so it
# errs toward stopping early. The review digest's meter counts the same way.
CLASSIFIER_REQUESTS_SQL = ("count(*) FILTER (WHERE tokens_used > 0) + count(*) FILTER "
                           f"(WHERE tokens_used > 0 AND result_status IN {SYNTH_STATUSES})")
# Only questions that reached the LLM are logged, and every one counts toward the account's
# daily cap except our own failures (classifier, synth or conduct check, or the name
# catalog, unavailable), a "High demand" / "Daily question limit" reply (rate_limited), and
# a "which one do you mean?" reply (ambiguous): the user got no answer, so "try again" or
# picking a name mustn't use up a day that drops to CONSTRAINED_SESSION_CAP when busy.
UNCOUNTED_STATUSES = ("gate_error", "llm_error", "conduct_error", "names_error",
                      "rate_limited", "ambiguous")
# A rate_limited or ambiguous reply still ran the classifier, so only this many of each a
# day are free; past it they count again, or a busy minute or a run of bare surnames would
# hand out unlimited classifier calls.
FREE_RATE_LIMITED_PER_DAY = 5
FREE_AMBIGUOUS_PER_DAY = 5

# Per-minute (TPM) limits — the real concurrency bottleneck. gpt-oss-120b free tier = 8K tokens/min
# and 10 requests/min per key (confirmed from the Groq dashboard). The minute guard sums every logged token, and an
# answered question now makes three calls: the classifier (~1000-token prompt since it routes to
# a tool, up to 500 out on gpt-oss-20b), the synth (~2550 with a card: the cards prompt for a plain
# one-professor question is ~1170 tokens, up from ~740, and its follow-up, ranking, comparison
# and no-comments parts add up to ~360 more only when they apply, plus ~135 for DEMEANOR_NOTE), and the conduct check
# (~450-token prompt plus the answer, up to 500 out). EST_TOKENS_PER_Q is what an in-flight
# question reserves until its row is logged: ~4770 for all three, estimated from those budgets,
# not yet measured live (ask_log.tokens_used holds the real total per question). It was 3500
# with the ~550-token classifier prompt, 3900 at ~760 (before conduct_question) and 4050 at
# ~895 (before the follow-up line), 4110 at ~955 (before the mean/scary rules) and 4160 before
# the cards prompt doubled; tests/test_chat_throttle.py fails if either prompt grows again
# without this following it. A follow-up also carries the previous answer, which isn't
# counted. One key sustains ~1.4 answered questions/min (6800 usable / ~4770). The guard runs
# after the classifier, so a burst of classifier-only replies isn't held to it (15 in one
# minute on 2026-12-10): past 10 requests a minute on a key, llm_adapter._create moves to the
# next one.
TPM_PER_KEY = 8000
EST_TOKENS_PER_Q = 4770
# The classifier prompt size without the question (llm_adapter._CLASSIFY_PROMPT, chars/4,
# ~963 now) that EST_TOKENS_PER_Q was last sized for.
EST_SIZED_FOR_CLASSIFY_PROMPT = 963
# The same for the answer-card prompt a plain one-professor question gets
# (chat_answer.system_prompt with no situational parts, chars/4).
EST_SIZED_FOR_CARDS_PROMPT = 1170
# What a follow-up reserves on top of EST_TOKENS_PER_Q: rules 9 and 11 (~120 tokens over the
# plain prompt), the previous answer (up to ~350) and a joined question of up to 500 chars
# (~125) read by both the classifier and the synth. ~720, rounded up (review on #308).
EST_FOLLOW_UP_EXTRA = 800
# The follow-up prompt (rules 9 and 11 on) that EST_FOLLOW_UP_EXTRA was sized for, chars/4.
EST_SIZED_FOR_FOLLOW_UP_PROMPT = 1288


def est_tokens_for(follow_up):
    """The minute reservation for a question: more for a follow-up (EST_FOLLOW_UP_EXTRA)."""
    return EST_TOKENS_PER_Q + (EST_FOLLOW_UP_EXTRA if follow_up else 0)

def daily_budget(num_keys):
    return PER_KEY_DAILY * max(num_keys, 1)

def minute_token_budget(num_keys):
    return TPM_PER_KEY * max(num_keys, 1)

def classifier_budget(num_keys):
    return CLASSIFIER_RPD_PER_KEY * max(num_keys, 1) - AGENT_DAILY_REQUESTS

def classifier_budget_hit(query_one_fn, num_keys):
    """True when today's gpt-oss-20b requests leave no room for a whole question (the
    classifier and the conduct check). Checked before the classifier, so a question past it
    makes no Groq call and gets the "Daily question limit" reply instead of Groq's 429.
    Reserves the question's two requests under the lock on a False verdict, as
    global_budget_hit does, so questions still in flight count before their ask_log rows
    exist. Callers release_reservation("classifier", 2) once the row is logged."""
    with _reservation_lock:
        now_ts = time.time()
        _sweep_reservations(now_ts, "classifier")
        row = query_one_fn(f"SELECT {CLASSIFIER_REQUESTS_SQL} AS c FROM ask_log "
                           "WHERE created_at >= date_trunc('day', now())")
        in_flight = sum(amt for _, amt in _reservations["classifier"])
        if ((row or {}).get("c", 0) or 0) + in_flight + 2 > classifier_budget(num_keys):
            return True
        _reservations["classifier"].append((now_ts + RESERVATION_TTL, 2))
        return False

# --- Issue 18: check-then-act race guard -----------------------------------
# Railway runs a single process; gunicorn threads share this memory, so a
# module-level lock + in-flight reservation counters close the race between
# reading today's DB count and the ask_log INSERT that will record it.
# In-flight reservations expire on their own (RESERVATION_TTL) so a request
# that never calls release_reservation() (e.g. it crashes) can't wedge the
# counters open forever. Multi-worker/multi-process deployments would need a
# DB-side reservation instead — not implemented here.
RESERVATION_TTL = 30  # seconds; well over the slowest expected generate() call
_reservation_lock = threading.Lock()
_reservations = {"daily": [], "minute_tokens": [], "classifier": []}  # list of (expires_at, amount)

def _sweep_reservations(now_ts, kind):
    _reservations[kind] = [(exp, amt) for exp, amt in _reservations[kind] if exp > now_ts]

def release_reservation(kind, amount=1):
    """Call in a `finally` around generate() once the ask_log row has been written,
    so the in-flight reservation doesn't double-count once the DB reflects it."""
    now_ts = time.time()
    with _reservation_lock:
        for i, (exp, amt) in enumerate(_reservations[kind]):
            if amt == amount:
                del _reservations[kind][i]
                return
        # nothing to release (already expired/swept) — no-op

def tokens_used_last_minute(query_one_fn, now=None):
    """Sum tokens_used across the pool over the last 60s (from ask_log). Proactive TPM guard:
    lets the throttle degrade gracefully BEFORE Groq returns a 429."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=60)
    row = query_one_fn(
        "SELECT coalesce(sum(tokens_used), 0) AS t FROM ask_log WHERE created_at > %s",
        (cutoff,))
    return (row or {}).get("t", 0) or 0

def minute_capacity_ok(query_one_fn, num_keys, est_tokens=EST_TOKENS_PER_Q, now=None):
    """True if this question fits under the pool's per-minute token ceiling (with safety margin).
    False => the minute is saturated; the orchestrator must degrade to keyword fallback (no LLM call).
    Issue 18: reserves est_tokens under the lock on a True verdict, so concurrent in-flight
    requests are visible to each other before any of their ask_log rows exist. Callers should
    release_reservation("minute_tokens", est_tokens) once tokens_used is actually logged."""
    with _reservation_lock:
        now_ts = time.time()
        _sweep_reservations(now_ts, "minute_tokens")
        used = tokens_used_last_minute(query_one_fn, now)
        in_flight = sum(amt for _, amt in _reservations["minute_tokens"])
        if used + in_flight + est_tokens > minute_token_budget(num_keys) * SAFE_THRESHOLD:
            return False
        _reservations["minute_tokens"].append((now_ts + RESERVATION_TTL, est_tokens))
        return True

# Per account, per minute (issue 272). An answered question costs ~3,300-5,000 tokens, so one
# account asking every few seconds filled the shared minute budget above and turned everyone
# else's questions into "High demand". Counts the account's logged questions in the last
# minute plus its in-flight ones, so a burst sent at once can't all slip past before any row
# is written. minute_capacity_ok stays the backstop for many accounts at once.
ACCOUNT_PER_MINUTE = 3
ACCOUNT_MINUTE_BANNER = ("You're asking questions quickly. Wait a minute before asking again. "
                         "Showing keyword results.")
_account_in_flight = {}  # session_token -> [expires_at, ...]
# Our own failures (the classifier or the name catalog down): the first few a minute are free,
# so "try again" isn't limited, but a question made to fail the classifier can't run it
# without limit. Everything else ran the classifier and counts, "which one do you mean?"
# replies included: a bare surname asked over and over would otherwise fill the shared budget.
_MINUTE_UNCOUNTED = ("gate_error", "names_error")
FREE_FAILURES_PER_MINUTE = 2

def account_minute_ok(session_token, query_one_fn):
    """True, reserving an in-flight slot, if the account has asked fewer than
    ACCOUNT_PER_MINUTE questions in the last minute. Release it with release_account once the
    question is done. The count is read before taking the lock, which every account's
    question takes, so a slow query doesn't hold up the others."""
    row = query_one_fn(
        "SELECT count(*) FILTER (WHERE result_status <> ALL(%s)) AS c, "
        "count(*) FILTER (WHERE result_status = ANY(%s)) AS f FROM ask_log "
        "WHERE session_token = %s AND created_at > now() - INTERVAL '60 seconds'",
        (list(_MINUTE_UNCOUNTED), list(_MINUTE_UNCOUNTED), session_token)) or {}
    used = (row.get("c", 0) or 0) + max((row.get("f", 0) or 0) - FREE_FAILURES_PER_MINUTE, 0)
    with _reservation_lock:
        now_ts = time.time()
        live = [t for t in _account_in_flight.get(session_token, []) if t > now_ts]
        if used + len(live) >= ACCOUNT_PER_MINUTE:
            if live:
                _account_in_flight[session_token] = live
            else:
                _account_in_flight.pop(session_token, None)
            return False
        _account_in_flight[session_token] = live + [now_ts + RESERVATION_TTL]
        return True

def release_account(session_token):
    with _reservation_lock:
        live = _account_in_flight.get(session_token)
        if live:
            live.pop(0)
        if not live:
            _account_in_flight.pop(session_token, None)

def _today_ok_count(query_one_fn, today_count_memo=None):
    # Issue 26: sargable predicate (`created_at >= date_trunc(...)` instead of
    # wrapping the column) so the al_status/created_at index can drive this,
    # instead of a full scan of every historical 'ok' row.
    # today_count_memo lets a caller that already fetched this once this request
    # (global_budget_hit + session_allowed->projected_daily_usage both need it)
    # pass it straight through instead of querying twice. Default (None) preserves
    # the original always-query behavior for any caller that doesn't thread it.
    # Issue 7: this feeds global_budget_hit/projected_daily_usage, which meter synth
    # spend — cache hits ('ok_cached') cost zero synth tokens and must NOT count here,
    # but a 'validation_failed' or 'conduct_error' answer paid for the whole synth and must.
    if today_count_memo is not None:
        return today_count_memo
    row = query_one_fn(
        "SELECT count(*) AS c FROM ask_log "
        "WHERE created_at >= date_trunc('day', now()) "
        "AND result_status IN ('ok', 'validation_failed', 'conduct_error')")
    return (row or {}).get("c", 0) or 0

def today_ok_count(query_one_fn, today_count_memo=None):
    """Public wrapper (Issue 26): lets callers outside this module fetch today's
    'ok' count once and thread it into both global_budget_hit and session_allowed
    via today_count_memo, instead of each calling the private helper separately."""
    return _today_ok_count(query_one_fn, today_count_memo)

def projected_daily_usage(query_one_fn, now=None, today_count_memo=None):
    now = now or datetime.now(timezone.utc)
    minute_of_day = now.hour * 60 + now.minute
    if minute_of_day < 30:
        return 0
    calls = _today_ok_count(query_one_fn, today_count_memo)
    return int((calls / minute_of_day) * 1440)

def is_constrained(query_one_fn, num_keys, now=None, today_count_memo=None):
    return projected_daily_usage(query_one_fn, now, today_count_memo) > daily_budget(num_keys) * SAFE_THRESHOLD

def global_budget_hit(query_one_fn, num_keys, today_count_memo=None):
    """Issue 18: reserve-then-check under a lock so concurrent requests can't all
    read the same DB count and all pass. Returns True (budget hit, caller must
    fall back) or False (allowed — and reserves a slot so the next concurrent
    caller sees it). Callers that get `False` (allowed) should release the
    reservation via release_reservation("daily") once the ask_log row for this
    question has actually been written (in a `finally` around generate())."""
    with _reservation_lock:
        now_ts = time.time()
        _sweep_reservations(now_ts, "daily")
        db_count = _today_ok_count(query_one_fn, today_count_memo)
        in_flight = sum(amt for _, amt in _reservations["daily"])
        if db_count + in_flight >= daily_budget(num_keys):
            return True
        _reservations["daily"].append((now_ts + RESERVATION_TTL, 1))
        return False

def session_allowed(session_token, query_one_fn, num_keys, now=None, today_count_memo=None):
    cap = (CONSTRAINED_SESSION_CAP if is_constrained(query_one_fn, num_keys, now, today_count_memo)
           else SESSION_DAILY_CAP)
    # Issue 19: this is a per-DAY cap (matches the "today's question limit" banner),
    # not the 60s window it used to check. Every logged question reached the LLM (at least
    # the classifier), so all of them count but UNCOUNTED_STATUSES: refusals, site-help
    # verdicts, out-of-scope questions and failed validations included. Checked before the
    # classifier runs, so an account over its cap costs nothing. rate_limited and
    # ambiguous replies count only past FREE_RATE_LIMITED_PER_DAY / FREE_AMBIGUOUS_PER_DAY
    # of each.
    row = query_one_fn(
        "SELECT count(*) FILTER (WHERE result_status <> ALL(%s)) AS c, "
        "count(*) FILTER (WHERE result_status = 'rate_limited') AS r, "
        "count(*) FILTER (WHERE result_status = 'ambiguous') AS a FROM ask_log "
        "WHERE session_token = %s AND created_at >= date_trunc('day', now())",
        (list(UNCOUNTED_STATUSES), session_token))
    row = row or {}
    used = ((row.get("c", 0) or 0)
            + max((row.get("r", 0) or 0) - FREE_RATE_LIMITED_PER_DAY, 0)
            + max((row.get("a", 0) or 0) - FREE_AMBIGUOUS_PER_DAY, 0))
    if used >= cap:
        return False, "rate_limited"
    return True, None

def _count_adapter(fn):
    # adapt the test's dict-returning fn to query_one_fn shape
    return fn

def selftest():
    fails = []
    def check(label, cond):
        if not cond: fails.append(label)
        print(("PASS" if cond else "FAIL") + ": " + label)

    noon = datetime(2026, 6, 28, 12, 0, tzinfo=timezone.utc)  # minute_of_day = 720

    # budget scales with key count: 1 key -> 40/day, 3 keys -> 120/day
    check("budget scales per key", daily_budget(1) == 40 and daily_budget(3) == 120)
    check("budget floors at 1 key", daily_budget(0) == 40)

    # 3 keys -> budget 120, threshold 0.85*120 = 102.
    # 120 ok-calls by noon -> rate 120/720/min -> *1440 = 240 projected > 102 -> constrained
    def q1(sql, params=None): return {"c": 120}
    check("busy day projects over threshold", is_constrained(_count_adapter(q1), num_keys=3, now=noon) is True)

    def q0(sql, params=None): return {"c": 5}
    check("quiet day not constrained", is_constrained(_count_adapter(q0), num_keys=3, now=noon) is False)

    # global backstop at the pool budget (3 keys -> 120)
    def qfull(sql, params=None): return {"c": 120}
    check("global budget hit at pool ceiling", global_budget_hit(_count_adapter(qfull), num_keys=3) is True)

    # per-session cap only bites in constrained mode
    def q_session(sql, params=None):
        # return projection-high for the day count, and 3 recent for the session count
        return {"c": 3} if "session_token" in sql else {"c": 120}
    ok, status = session_allowed("sess1", _count_adapter(q_session), num_keys=3, now=noon)
    check("constrained session over cap denied", ok is False and status == "rate_limited")

    # normal (quiet) mode: session is always allowed
    ok2, status2 = session_allowed("sess1", _count_adapter(q0), num_keys=3, now=noon)
    check("normal-mode session allowed", ok2 is True and status2 is None)

    # --- per-minute TPM throttle ---
    check("minute budget scales per key", minute_token_budget(1) == 8000 and minute_token_budget(3) == 24000)
    check("minute budget floors at 1 key", minute_token_budget(0) == 8000)

    # 3 keys -> 24000/min budget, 0.85*24000 = 20400 usable.
    # quiet minute (2000 tok used) + one ~3900-tok question = 5900 <= 20400 -> OK
    # (Issue 18: an allowed call reserves est_tokens, so release it immediately to keep
    # each check below isolated from the others' in-flight reservations.)
    def q_quiet_min(sql, params=None): return {"t": 2000}
    check("quiet minute admits a question",
          minute_capacity_ok(_count_adapter(q_quiet_min), num_keys=3, now=noon) is True)
    release_reservation("minute_tokens", EST_TOKENS_PER_Q)

    # saturated minute (20000 tok used) + 3900 = 23900 > 20400 -> NOT ok (degrade to keyword)
    def q_busy_min(sql, params=None): return {"t": 20000}
    check("saturated minute rejects a question",
          minute_capacity_ok(_count_adapter(q_busy_min), num_keys=3, now=noon) is False)

    # single key, 1500 tokens already used (a classifier-only reply) + 4770 = 6270 vs
    # 0.85*8000=6800 -> OK. A whole answered question already logged leaves no room for a
    # second at ~4770 each.
    def q_onekey(sql, params=None): return {"t": 1500}
    check("1 key admits a question after a classifier-only reply in the minute",
          minute_capacity_ok(_count_adapter(q_onekey), num_keys=1, now=noon) is True)
    release_reservation("minute_tokens", EST_TOKENS_PER_Q)
    # 1 key, 7500 tokens already used + 4770 = 12270 > 6800 -> NOT ok
    def q_onekey_full(sql, params=None): return {"t": 7500}
    check("1 key rejects the 4th question in the minute",
          minute_capacity_ok(_count_adapter(q_onekey_full), num_keys=1, now=noon) is False)

    # --- Issue 19: session cap counts the whole day (and 'ok_cached'), not a 60s window ---
    seen_session_sql = {}
    def q_day_status(sql, params=None):
        seen_session_sql["sql"] = sql
        seen_session_sql["params"] = params
        return {"c": 3} if "session_token" in sql else {"c": 120}
    ok3, status3 = session_allowed("sess1", _count_adapter(q_day_status), num_keys=3, now=noon)
    check("session cap counts across the whole day", "date_trunc('day', now())" in seen_session_sql["sql"])
    check("session cap query has no 60s cutoff param", len(seen_session_sql["params"]) == 2)
    check("session cap counts everything but UNCOUNTED_STATUSES",
          seen_session_sql["params"][0] == ["gate_error", "llm_error", "conduct_error", "names_error",
                                            "rate_limited", "ambiguous"]
          and "<> ALL" in seen_session_sql["sql"])
    check("day cap of 3 denies the session", ok3 is False and status3 == "rate_limited")

    # "High demand" replies: the first FREE_RATE_LIMITED_PER_DAY are free, later ones count.
    def q_retries(counted, limited):
        return lambda sql, params=None: ({"c": counted, "r": limited} if "session_token" in sql
                                         else {"c": 120})
    ok5, _ = session_allowed("sess1", _count_adapter(q_retries(0, FREE_RATE_LIMITED_PER_DAY)),
                             num_keys=3, now=noon)
    check("free 'High demand' replies leave a constrained day untouched", ok5 is True)
    ok6, _ = session_allowed("sess1", _count_adapter(q_retries(0, FREE_RATE_LIMITED_PER_DAY + 3)),
                             num_keys=3, now=noon)
    check("'High demand' replies past the free ones count toward the cap", ok6 is False)
    ok7, _ = session_allowed("sess1", _count_adapter(q_retries(2, FREE_RATE_LIMITED_PER_DAY + 1)),
                             num_keys=3, now=noon)
    check("2 answers + 1 counted retry reaches a cap of 3", ok7 is False)

    # "Which one do you mean?" replies: a pick re-asks, so the first few are free too.
    def q_ambiguous(counted, ambiguous):
        return lambda sql, params=None: ({"c": counted, "r": 0, "a": ambiguous}
                                         if "session_token" in sql else {"c": 120})
    ok8, _ = session_allowed("sess1", _count_adapter(q_ambiguous(2, FREE_AMBIGUOUS_PER_DAY)),
                             num_keys=3, now=noon)
    check("a disambiguation and its pick cost one question, not two", ok8 is True)
    ok9, _ = session_allowed("sess1", _count_adapter(q_ambiguous(2, FREE_AMBIGUOUS_PER_DAY + 1)),
                             num_keys=3, now=noon)
    check("ambiguous replies past the free ones count toward the cap", ok9 is False)

    def q_two_today(sql, params=None):
        return {"c": 2} if "session_token" in sql else {"c": 120}
    ok4, status4 = session_allowed("sess1", _count_adapter(q_two_today), num_keys=3, now=noon)
    check("2 today (under cap of 3) allowed", ok4 is True and status4 is None)

    # --- Issue 26: sargable predicate, no date_trunc(column), and a memo avoids the 2nd query ---
    check("_today_ok_count predicate is sargable (no date_trunc on created_at)",
          "date_trunc('day', created_at)" not in seen_session_sql["sql"])
    seen_daily_sql = {}
    def q_track(sql, params=None):
        seen_daily_sql["sql"] = sql
        return {"c": 7}
    check("_today_ok_count sargable + counts ok only (Issue 7: not ok_cached)",
          _today_ok_count(_count_adapter(q_track)) == 7)
    check("no date_trunc(created_at) in _today_ok_count SQL",
          "date_trunc('day', created_at)" not in seen_daily_sql["sql"])
    check("_today_ok_count counts every paid synth, not ok_cached",
          "'ok', 'validation_failed', 'conduct_error'" in seen_daily_sql["sql"]
          and "ok_cached" not in seen_daily_sql["sql"])
    check("_today_ok_count memo skips the query entirely",
          _today_ok_count(lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not query")), today_count_memo=42) == 42)

    # --- Issue 18: concurrent global_budget_hit reservations are visible to each other ---
    def q_near_limit(sql, params=None): return {"c": 39}  # 1 key -> budget 40
    hit1 = global_budget_hit(_count_adapter(q_near_limit), num_keys=1)
    check("first caller at 39/40 is allowed (reserves a slot)", hit1 is False)
    hit2 = global_budget_hit(_count_adapter(q_near_limit), num_keys=1)
    check("second concurrent caller sees the in-flight reservation and is blocked", hit2 is True)
    release_reservation("daily", 1)
    hit3 = global_budget_hit(_count_adapter(q_near_limit), num_keys=1)
    check("after release, a caller is allowed again", hit3 is False)
    release_reservation("daily", 1)  # clean up so later runs of selftest() start fresh

    # real thread race: both threads read the same DB count (budget-1); with the lock+
    # reservation, exactly one must be allowed, not both (the original check-then-act bug).
    results = []
    barrier = threading.Barrier(2)
    def race_worker():
        barrier.wait()
        results.append(global_budget_hit(_count_adapter(q_near_limit), num_keys=1))
    t1 = threading.Thread(target=race_worker)
    t2 = threading.Thread(target=race_worker)
    t1.start(); t2.start()
    t1.join(); t2.join()
    check("exactly one of two racing threads is allowed", sorted(results) == [False, True])
    release_reservation("daily", 1)  # whichever thread's reservation is still outstanding

    # 1 key -> 8000*0.85=6800 usable; used so far leaves room for exactly one more question.
    near = int(SAFE_THRESHOLD * minute_token_budget(1)) - EST_TOKENS_PER_Q
    def q_near_minute_limit(sql, params=None): return {"t": near}
    ok_m1 = minute_capacity_ok(_count_adapter(q_near_minute_limit), num_keys=1, now=noon)
    check(f"first minute caller near cap ({near}+{EST_TOKENS_PER_Q}=6800) allowed", ok_m1 is True)
    ok_m2 = minute_capacity_ok(_count_adapter(q_near_minute_limit), num_keys=1, now=noon)
    check("second concurrent minute caller sees the reservation and is blocked",
          ok_m2 is False)
    release_reservation("minute_tokens", EST_TOKENS_PER_Q)

    print("ALL PASS" if not fails else f"{len(fails)} FAIL(s): " + ", ".join(fails))
    return 1 if fails else 0

def main():
    p = argparse.ArgumentParser(description="Adaptive question-path throttle.")
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args()
    if args.selftest:
        sys.exit(selftest())
    print("import-only module; use --selftest")

if __name__ == "__main__":
    main()
