"""Issue 272: one account asking every few seconds used the whole shared per-minute token
budget, and every other account's question then came back "High demand". Each account now
has its own limit per minute (chat_throttle.ACCOUNT_PER_MINUTE), checked before any LLM call,
with the shared budget kept as the backstop. Also issue 276's warning on the reply."""
import time
import types

from rag import chat_throttle
from rag.chat_question import handle_question
from rag.chat_throttle import ACCOUNT_MINUTE_BANNER, ACCOUNT_PER_MINUTE, account_minute_ok, release_account
from rag.name_catalog import build_catalog
from rag.name_resolver import find_mentions

CATALOG = build_catalog([{"slug": "john-rachlin", "name": "John Rachlin", "department": "Khoury"}], [])
TOKENS_PER_ANSWER = 4500     # measured 3,300-5,000 for an answered question


def _deps(log, strikes=0, last=None, cached=None):
    """Deps over an in-memory ask_log: rows of (session, status, tokens, logged_at)."""
    def query_one_fn(sql, params=()):
        now = time.time()
        if "60 seconds" in sql:
            mine = [st for s, st, _t, at in log if s == params[2] and now - at < 60]
            return {"c": sum(1 for st in mine if st not in params[0]),
                    "f": sum(1 for st in mine if st in params[0])}
        if "sum(tokens_used)" in sql:
            return {"t": sum(t for _s, _st, t, at in log if now - at < 60)}
        if "AS last" in sql:
            return {"last": last}
        if "result_status = ANY" in sql:
            return {"c": strikes}
        return {"c": 0}

    def log_fn(sql, params):
        # (query, mode, slug, status, count, answer, tokens, ms, session, flagged)
        log.append((params[8], params[3], params[6], time.time()))

    return types.SimpleNamespace(
        num_keys=4, log_fn=log_fn, query_one_fn=query_one_fn,
        cache_get_fn=lambda key: cached, cache_set_fn=lambda key, value: None,
        keyword_search_fn=lambda q: {"comments": [{"snippet": "rachlin"}], "professors": []},
        gate_fn=lambda q: {"ok": True, "status": "ok", "tool": "professor_info",
                           "professors": ["John Rachlin"], "courses": [],
                           "professors_or_courses": ["John Rachlin"], "message": None,
                           "classified": True, "tokens_used": 900},
        mentions_fn=lambda q, names, kinds=None: find_mentions(q, names, CATALOG, kinds=kinds),
        retrieve_fn=lambda q: {},
        entity_block_fn=lambda q, entity, corrected_from=None: {
            "professor_slug": entity.id, "course_code": None, "entity_key": entity.id,
            "facts": {"kind": "professor", "name": entity.name, "total_reviews": 40},
            "comments": [], "comment_count": 0},
        generate_fn=lambda q, blocks: {"text": "Students say he is clear.",
                                       "tokens_used": TOKENS_PER_ANSWER - 900 - 300,
                                       "num_sources": 0, "source_entities": [],
                                       "sources_comments": []},
        conduct_check_fn=lambda answer: {"conduct_claim": False, "error": False, "tokens_used": 300})


def setup_function():
    chat_throttle._reservations["daily"].clear()
    chat_throttle._reservations["minute_tokens"].clear()
    chat_throttle._account_in_flight.clear()


def test_one_fast_account_is_limited_and_the_others_still_get_answers():
    log = []
    replies = [handle_question("is John Rachlin good?", "account-A", _deps(log))[0]
               for _ in range(12)]
    modes = [r["mode"] for r in replies]
    assert modes[:ACCOUNT_PER_MINUTE] == ["question"] * ACCOUNT_PER_MINUTE
    assert all(r.get("banner") == ACCOUNT_MINUTE_BANNER for r in replies[ACCOUNT_PER_MINUTE:])
    # Refused questions never reach the LLM, so they are not logged and cost nothing.
    assert len(log) == ACCOUNT_PER_MINUTE
    b, _ = handle_question("is John Rachlin good?", "account-B", _deps(log))
    assert b["mode"] == "question" and "High demand" not in str(b)


def test_questions_in_flight_count_toward_the_limit():
    q = lambda sql, params=(): {"c": 0}
    assert all(account_minute_ok("acct", q) for _ in range(ACCOUNT_PER_MINUTE))
    assert account_minute_ok("acct", q) is False
    assert account_minute_ok("other", q) is True
    release_account("acct")
    assert account_minute_ok("acct", q) is True


def test_the_shared_minute_budget_is_still_the_backstop():
    log = [(f"acct-{i}", "ok", 5000, time.time()) for i in range(6)]   # 30,000 tokens this minute
    reply, _ = handle_question("is John Rachlin good?", "account-C", _deps(log))
    assert "High demand" in reply["banner"]


def test_the_question_after_a_strike_carries_a_warning_and_the_cache_is_untouched():
    cached = {"mode": "question", "answer": "cached", "professor_slug": "john-rachlin"}
    reply, _ = handle_question("is John Rachlin good?", "account-D",
                               _deps([], strikes=1, last="off_topic", cached=cached))
    assert reply["answer"] == "cached" and reply["warning"].startswith("Heads up: 1 of your")
    assert "warning" not in cached
    reply, _ = handle_question("is John Rachlin good?", "account-D",
                               _deps([], strikes=1, last="ok", cached=cached))
    assert "warning" not in reply


def test_which_one_replies_count_toward_the_limit():
    # Each "which one do you mean?" reply ran the classifier, so asking a bare surname over
    # and over is limited like any other question.
    log = [("account-E", "ambiguous", 1100, time.time()) for _ in range(ACCOUNT_PER_MINUTE)]
    reply, _ = handle_question("is John Rachlin good?", "account-E", _deps(log))
    assert reply.get("banner") == ACCOUNT_MINUTE_BANNER


def test_our_own_failures_do_not_count_toward_the_limit():
    # The classifier or the name catalog was down: the account may try again.
    log = [("account-F", st, 0, time.time()) for st in ("gate_error", "names_error")]
    reply, _ = handle_question("is John Rachlin good?", "account-F", _deps(log))
    assert reply["mode"] == "question"


def test_failures_past_the_free_ones_count():
    # A question made to fail the classifier can't run it without limit.
    log = [("account-G", "gate_error", 900, time.time()) for _ in range(5)]
    reply, _ = handle_question("is John Rachlin good?", "account-G", _deps(log))
    assert reply.get("banner") == ACCOUNT_MINUTE_BANNER


def test_the_count_query_runs_outside_the_shared_lock():
    # Review finding: the per-account count is one DB round trip, and holding the lock every
    # account's question takes during it would queue all of Ask behind it.
    held = []

    def q(sql, params=()):
        held.append(chat_throttle._reservation_lock.locked())
        return {"c": 0, "f": 0}
    assert account_minute_ok("acct-lock", q) is True
    assert held == [False]


def test_a_limited_question_runs_one_keyword_search():
    # Review finding: the limited reply isn't logged, so it must not fan out into the
    # fallback's several searches for every question past the limit.
    log = [("account-H", "ok", 0, time.time()) for _ in range(ACCOUNT_PER_MINUTE)]
    searched = []
    d = _deps(log)
    d.keyword_search_fn = lambda term: searched.append(term) or {"comments": [], "professors": []}
    reply, _ = handle_question("which music department classes have the hardest exams",
                               "account-H", d)
    assert reply["banner"].startswith("You're asking questions quickly")
    assert len(searched) == 1
