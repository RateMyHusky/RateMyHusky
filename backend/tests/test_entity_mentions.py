"""PR 221 re-review: "summarize the reviews for <professor>" got the site-help prompt (the
word "review" is a help keyword), and picking "Other" told the user to name a professor they
had already named. A question whose own words name a professor or course skips site help,
and the Ask path falls back to those names when the classifier gives none."""
import pytest

from rag.entity_mentions import load_names, mentions
from tests.test_chat_question import q_client, _auth_headers, _disambiguation_deps  # noqa: F401

NAMES = {"surnames": {"guha", "rachlin", "lee", "wu", "young"}, "codes": {"CS3500", "DS3000"}}
ORIGIN = "http://localhost:5173"


@pytest.mark.parametrize("q, want", [
    ("Can you summarize the reviews for Guha?", ["Guha"]),
    ("What do Reddit and RMP say about Guha's exams vs rachlin", ["Guha", "rachlin"]),
    ("is cs 3500 hard", ["CS3500"]),
    ("Wu ds3000 reviews", ["Wu", "DS3000"]),
    ("Lee, Guha or Rachlin?", ["Lee", "Guha"]),          # at most two, like the classifier
])
def test_names_in_the_question_are_found(q, want):
    assert mentions(q, NAMES) == want


@pytest.mark.parametrize("q", [
    "how do reviews and ratings work",
    "where does the data come from in fall 2025",      # not a catalog course code
    "is CS 9999 hard",                                 # a code the catalog doesn't have
    "Is Professor Young good",                         # a surname that is an everyday word
    "how do I report a bug",
    "",
])
def test_site_questions_name_no_one(q):
    assert mentions(q, NAMES) == []


def test_no_catalog_names_no_one():
    assert mentions("summarize the reviews for Guha", None) == []


def test_load_names_reads_surnames_and_squashed_codes():
    def query_fn(sql, params):
        if "professors_catalog" in sql:
            return [{"name": "Olin Guha"}, {"name": "José  Núñez"}, {"name": ""}]
        return [{"code": "CS3500"}, {"code": "DS 3000"}, {"code": None}]
    assert load_names(query_fn) == {"surnames": {"guha", "nunez"}, "codes": {"CS3500", "DS3000"}}


# ── the /api/chat route ──

@pytest.fixture(autouse=True)
def _reset_limiter():
    """These posts must not push later tests past /api/chat's 30 a minute."""
    yield
    import server
    server.limiter.reset()


@pytest.fixture
def catalog(monkeypatch):
    import server
    monkeypatch.setattr(server, "_ask_entity_names", lambda: NAMES)


def test_a_question_naming_a_professor_skips_site_help(q_client, catalog):
    resp = q_client.post("/api/chat", json={"q": "Can you summarize the reviews for Guha?"},
                         headers={"Origin": ORIGIN})
    # Past site help: signed out, so the answer path asks for sign-in.
    assert resp.status_code == 401


def test_a_site_question_still_gets_site_help(q_client, catalog):
    resp = q_client.post("/api/chat", json={"q": "how do reviews work"}, headers={"Origin": ORIGIN})
    assert resp.status_code == 200 and resp.get_json()["mode"] == "site_help_choice"


@pytest.mark.parametrize("q, topics", [
    ("How do I leave a review for Guha?", ["rate"]),
    ("How do I rate Guha?", ["rate"]),
    ("What does the sentiment bar on Guha's page mean?", ["sentiment"]),
    ("Why doesn't Guha have a photo?", ["photos"]),
    ("CS3500 is not listed on Rachlin's page", ["missing_course"]),
])
def test_a_question_naming_someone_keeps_the_topics_about_one_professor(q_client, catalog, q, topics):
    # Review finding: these topics are about one professor or course, so a name in the
    # question must not hide them. General topics it also matches are dropped.
    resp = q_client.post("/api/chat", json={"q": q}, headers={"Origin": ORIGIN})
    body = resp.get_json()
    assert resp.status_code == 200 and body["mode"] == "site_help_choice"
    assert [o["id"] for o in body["options"]] == topics


def test_named_topics_are_real_topics_and_keywords():
    from rag import site_help
    by_id = {e.id: e for e in site_help.ENTRIES}
    assert set(site_help.NAMED_TOPICS) <= set(by_id)
    for topic, allowed in site_help.NAMED_TOPICS.items():
        assert allowed is None or allowed <= set(by_id[topic].keywords), topic


@pytest.mark.parametrize("q", ["How do students rate Guha?", "What is the sentiment on Guha?",
                               "Does Guha give good feedback?"])
def test_everyday_words_in_a_question_about_someone_skip_site_help(q_client, catalog, q):
    # Re-review finding: "rate", "sentiment" and "feedback" are everyday words in a question
    # about the professor, so with a name they don't bring the help prompt back.
    resp = q_client.post("/api/chat", json={"q": q}, headers={"Origin": ORIGIN})
    assert resp.status_code == 401        # past site help, to the answer path


def test_an_unreadable_catalog_keeps_site_help(q_client, monkeypatch):
    import server
    monkeypatch.setattr(server, "_ask_entity_names", lambda: None)
    resp = q_client.post("/api/chat", json={"q": "summarize the reviews for Guha"},
                         headers={"Origin": ORIGIN})
    assert resp.status_code == 200 and resp.get_json()["mode"] == "site_help_choice"


def test_the_names_loader_fails_soft_and_caches(monkeypatch):
    import server
    store = {}
    monkeypatch.setattr(server, "cache_get", lambda k: store.get(k))
    monkeypatch.setattr(server, "cache_set", lambda k, v: store.__setitem__(k, v))
    monkeypatch.setattr(server, "_ask_names_failed_at", 0.0)
    attempts = []
    def boom(sql, params=None):
        attempts.append(sql)
        raise RuntimeError("db down")
    monkeypatch.setattr(server, "query", boom)
    assert server._ask_entity_names() is None and store == {}
    # Review finding: after a failure, site help doesn't wait on another connect attempt.
    assert server._ask_entity_names() is None and len(attempts) == 1
    monkeypatch.setattr(server, "_ask_names_failed_at",
                        server._ask_names_failed_at - server.ASK_NAMES_RETRY_SECONDS)
    calls = []
    monkeypatch.setattr(server, "query", lambda sql, params=None: calls.append(sql) or [])
    assert server._ask_entity_names() == {"surnames": set(), "codes": set()}
    server._ask_entity_names()
    assert len(calls) == 2          # one load (two queries), then the cache


# ── handle_question's fallback when the classifier names no one ──

def test_a_name_the_classifier_missed_is_still_answered_about():
    from rag.chat_question import handle_question
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": [],
                           "professor_or_course": None, "message": None},
        retrieve_fn=lambda q, hint: {},
        mentions_fn=lambda q: ["Lee"])
    payload, code = handle_question("summarize the reviews for Lee", "user-123", deps)
    # Lee is shared, so the name goes to the pick-a-professor reply, not "search for one".
    assert code == 200 and payload["mode"] == "disambiguation" and payload["ambiguous"] == "Lee"


def test_a_named_professor_overrides_a_site_question_verdict():
    from rag.chat_question import handle_question
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": False, "status": "site_help_llm", "professors_or_courses": [],
                           "professor_or_course": None, "message": None,
                           "classified": True, "tokens_used": 10},
        mentions_fn=lambda q: ["Lee"])
    payload, _ = handle_question("summarize the reviews for Lee", "user-123", deps)
    assert payload["mode"] == "disambiguation"


def test_a_failing_name_check_changes_nothing():
    from rag.chat_question import handle_question
    def boom(q):
        raise RuntimeError("catalog down")
    deps = _disambiguation_deps(
        query_one_fn=lambda sql, params=(): {"c": 0},
        gate_fn=lambda q: {"ok": False, "status": "site_help_llm", "professors_or_courses": [],
                           "professor_or_course": None, "message": None,
                           "classified": True, "tokens_used": 10},
        mentions_fn=boom)
    payload, _ = handle_question("what does this thing do", "user-123", deps)
    assert payload["mode"] == "site_help" and payload["id"] == "menu"


def test_a_course_listing_wins_over_a_surname_in_the_question(monkeypatch):
    """Review finding: "the easiest English courses" must not become a question about a
    Professor English. The listing and ranking checks run before the name fallback."""
    from rag import chat_question
    named = []
    monkeypatch.setattr(chat_question, "_handle_course_list",
                        lambda q, block, deps, log, today: ({"mode": "course_list"}, 200))
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": [],
                           "professor_or_course": None, "message": None},
        retrieve_fn=lambda q, hint: {"kind": "course_list"},
        mentions_fn=lambda q: named.append(q) or ["English"])
    payload, _ = chat_question.handle_question("what are the easiest English courses", "u", deps)
    assert payload["mode"] == "course_list" and named == []
