"""PR 221 re-review: "summarize the reviews for <professor>" got the site-help prompt (the
word "review" is a help keyword), and picking "Other" told the user to name a professor they
had already named. A question whose own words name a professor or course skips site help,
and the Ask path falls back to those names when the classifier gives none."""
import pytest

from rag.entity_mentions import mentions
from rag.name_catalog import build_catalog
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
    "are young professors easier",                     # a surname that is an everyday word
    "how do I report a bug",
    "",
])
def test_site_questions_name_no_one(q):
    assert mentions(q, NAMES) == []


def test_no_catalog_names_no_one():
    assert mentions("summarize the reviews for Guha", None) == []


def test_the_catalogs_site_help_names_are_surnames_squashed_codes_and_titles():
    names = build_catalog(
        [{"slug": "olin-guha", "name": "Olin Guha"}, {"slug": "jose-nunez", "name": "José  Núñez"},
         {"slug": "blank", "name": ""}],
        [{"code": "CS3500", "name": "Object-Oriented Design"}, {"code": "DS 3000", "name": None},
         {"code": None, "name": "Algorithms"}]).site_help_names()
    assert names["surnames"] == {"guha", "nunez"} and names["codes"] == {"CS3500", "DS3000"}
    assert names["full_names"] == {"olin guha", "jose nunez"}
    # Hyphens break words; a one-word title is too risky to count as naming a course.
    assert names["titles"] == {"object oriented design"} and names["title_max_words"] == 3
    assert names["title_parts"] == {"object oriented", "oriented design"}


def test_a_part_that_is_another_courses_whole_title_is_a_title():
    names = build_catalog([], [{"code": "DS3000", "name": "Foundations of Data Science"},
                               {"code": "DS2000", "name": "Data Science"}]).site_help_names()
    assert "data science" in names["titles"] and "data science" not in names["title_parts"]


def test_title_phrases_skip_filler_edges_and_everyday_words():
    from rag.entity_mentions import _title_phrases
    whole, parts = _title_phrases("Foundations of Data Science")
    assert whole == "foundations of data science" and "data science" in parts
    assert "of data" not in parts and "foundations of" not in parts and whole not in parts
    assert _title_phrases("Course Review") == (None, set())   # only everyday words
    assert _title_phrases("Algorithms") == (None, set())      # one word


def test_a_long_titles_later_words_still_count():
    # Review finding: titles were cut to their first 8 words, so later parts never matched.
    from rag.entity_mentions import _title_phrases
    title = "Topics in Media and Screen Studies on Gender Race and Digital Cultures"
    whole, parts = _title_phrases(title)
    assert whole == title.lower() and "digital cultures" in parts
    assert all(len(p.split()) <= 8 for p in parts)


# ── course titles (site help only) ──

TITLED = {**NAMES,
          "titles": {"foundations of data science", "discrete structures", "object oriented design",
                     "computer science and its applications", "co op work experience",
                     "topics in media and screen studies on gender race and digital cultures"},
          "title_parts": {"data science", "object oriented", "oriented design", "computer science",
                          "co op", "work experience", "digital cultures"}}


def _help_ids(q, names=TITLED):
    from rag.entity_mentions import site_help_hits
    return [h.entry.id for h in site_help_hits(q, names)]


@pytest.mark.parametrize("q", [
    "Is Foundations of Data Science hard?",
    "is data science a lot of work",
    "What are the reviews like for Discrete Structures?",
    "summarize the reviews for Foundations of Data Science",
    "where do the topics in media and screen studies on gender race and digital cultures "
    "reviews come from",                                       # a whole title over 8 words
])
def test_a_course_title_question_gets_no_site_help(q):
    assert _help_ids(q) == []


@pytest.mark.parametrize("q, want", [
    # Review finding: a part of a title alone ("co op", "computer science") is everyday
    # Northeastern talk, so the question's other help words still count.
    ("how do I search for co-op courses", ["search"]),
    ("where can I compare computer science professors", ["compare"]),
    ("where does the data come from", ["data_sources"]),
    ("how do I rate Foundations of Data Science", ["rate"]),   # a named topic survives
    ("CS3500 isn't listed on Guha's page", ["missing_course"]),
])
def test_site_questions_keep_their_help_topics(q, want):
    assert _help_ids(q) == want


@pytest.mark.parametrize("q", [
    # Review finding (#309): a grade-distribution question that names a professor or course
    # is offered the chart explanation, through the path server.py uses.
    "why does Guha have no grade distribution",
    "what's Guha's grade distribution",
    "grade distribution for Guha",
    "compare Guha and Lee grade distributions",
    "show me the grade distribution for CS3500",
])
def test_named_grade_distribution_questions_get_the_grades_topic(q):
    assert _help_ids(q) == ["grades"]


def test_no_catalog_keeps_every_help_topic():
    assert _help_ids("where does the data come from", None) == ["data_sources"]


# ── everyday-word surnames ──

COMMON = {"surnames": {"west", "spring", "guha"}, "codes": set()}


@pytest.mark.parametrize("q, want", [
    ("summarize the reviews for Prof West", ["West"]),     # after a title
    ("what do people say about West's exams", ["West"]),  # capitalised possessive
    ("is professor West tough", ["West"]),
])
def test_an_everyday_word_surname_counts_when_marked_as_a_name(q, want):
    # Review finding: "West" was on the everyday list, so Prof West could never be named.
    assert mentions(q, COMMON) == want and mentions(q, COMMON, strict=True) == want


@pytest.mark.parametrize("q", ["where is the west campus data from", "West campus reviews",
                               "this spring's schedule", "Spring's courses with no exams",
                               "is the West Village close",
                               # Review finding: lower case after a title is still the word
                               # ("the professor page"); the classifier can name "prof west".
                               "is professor west tough"])
def test_an_unmarked_everyday_word_surname_names_no_one(q):
    assert mentions(q, COMMON) == []


# ── strict mode: the Ask fallback, where a wrong surname answers about the wrong professor ──

STRICT = {"surnames": {"guha", "rachlin", "spring", "green"}, "codes": {"CS3500"}}


@pytest.mark.parametrize("q, want", [
    ("Can you summarize the reviews for Guha?", ["Guha"]),    # capitalised mid-question
    ("what do people say about guha's exams", ["guha"]),      # possessive
    ("thoughts on prof rachlin", ["rachlin"]),                # after a title
    ("is cs3500 with green hard", ["CS3500"]),                # a code always counts
])
def test_strict_mode_keeps_words_that_read_as_names(q, want):
    assert mentions(q, STRICT, strict=True) == want


@pytest.mark.parametrize("q", [
    "which courses are offered in the spring",   # an everyday word, whatever the catalog holds
    "is the green line stop close to campus",    # lower case, no title or possessive
    "Green courses with no exams",               # capitalised only as the first word
    "Guha is a hard grader?",                     # a real surname, but first: can't tell
    "is guha a hard grader",                      # lower case, unmarked
])
def test_strict_mode_skips_everyday_words(q):
    assert mentions(q, STRICT, strict=True) == []


# ── the /api/chat route ──

@pytest.fixture(autouse=True)
def _reset_limiter():
    """These posts must not push later tests past /api/chat's 30 a minute."""
    yield
    import server
    server.limiter.reset()


# The catalog the route reads (server._ask_catalog): NAMES' surnames and codes.
_NAMES_PROFS = [{"slug": s, "name": n} for s, n in (
    ("olin-guha", "Olin Guha"), ("john-rachlin", "John Rachlin"), ("ann-lee", "Ann Lee"),
    ("jung-lee", "Jung Lee"), ("chieh-wu", "Chieh Wu"), ("will-young", "Will Young"))]
NAMES_CATALOG = build_catalog(_NAMES_PROFS, [{"code": "CS3500", "name": "Object-Oriented Design"},
                                             {"code": "DS3000", "name": "Foundations of Data Science"}])
# TITLED's course titles.
TITLED_CATALOG = build_catalog(_NAMES_PROFS, [
    {"code": "DS3000", "name": "Foundations of Data Science"},
    {"code": "CS1800", "name": "Discrete Structures"},
    {"code": "CS3500", "name": "Object-Oriented Design"},
    {"code": "CS1100", "name": "Computer Science and Its Applications"},
    {"code": "COOP3945", "name": "Co-op Work Experience"},
    {"code": "MSCR2500", "name": "Topics in Media and Screen Studies on Gender, Race, and Digital Cultures"}])


@pytest.fixture
def catalog(monkeypatch):
    import server
    monkeypatch.setattr(server, "_ask_catalog", lambda: NAMES_CATALOG)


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
    monkeypatch.setattr(server, "_ask_catalog", lambda: None)
    resp = q_client.post("/api/chat", json={"q": "summarize the reviews for Guha"},
                         headers={"Origin": ORIGIN})
    assert resp.status_code == 200 and resp.get_json()["mode"] == "site_help_choice"


def _fresh_catalog_holder(monkeypatch, version=1):
    """server._ask_catalog with nothing loaded yet, at data_version `version` (a list, so a
    test can move it)."""
    import server
    v = [version]
    monkeypatch.setattr(server, "data_version", lambda: v[0])
    monkeypatch.setattr(server, "_ask_catalog_state", {"catalog": None, "version": None})
    monkeypatch.setattr(server, "_ask_catalog_failed_at", 0.0)
    return server, v


def _counting_query(calls):
    return lambda sql, params=None: calls.append(sql) or []


def test_the_catalog_loader_fails_soft_and_caches(monkeypatch):
    server, _v = _fresh_catalog_holder(monkeypatch)
    attempts = []
    def boom(sql, params=None):
        attempts.append(sql)
        raise RuntimeError("db down")
    monkeypatch.setattr(server, "query", boom)
    assert server._ask_catalog() is None
    # Review finding: after a failure, site help doesn't wait on another connect attempt.
    assert server._ask_catalog() is None and len(attempts) == 1
    monkeypatch.setattr(server, "_ask_catalog_failed_at",
                        server._ask_catalog_failed_at - server.ASK_NAMES_RETRY_SECONDS)
    calls = []
    monkeypatch.setattr(server, "query", _counting_query(calls))
    cat = server._ask_catalog()
    assert not (cat.professors or cat.courses or any(cat.site_help_names().values()))
    server._ask_catalog()
    assert len(calls) == 3          # one load (three queries), then the held catalog


def test_a_failed_data_version_read_is_a_missing_catalog(monkeypatch):
    server, _v = _fresh_catalog_holder(monkeypatch)
    def down():
        raise RuntimeError("pool exhausted")
    monkeypatch.setattr(server, "data_version", down)
    assert server._ask_catalog() is None


def test_the_catalog_outlives_the_shared_page_cache(monkeypatch):
    # Review finding: the catalog sat in the FIFO page cache, so busy traffic evicted it and
    # a request thread paid for a rebuild.
    server, _v = _fresh_catalog_holder(monkeypatch)
    calls = []
    monkeypatch.setattr(server, "query", _counting_query(calls))
    first = server._ask_catalog()
    with server._cache_lock:
        server._cache.clear()
    assert server._ask_catalog() is first and len(calls) == 3


def test_the_catalog_reloads_when_the_data_version_moves(monkeypatch):
    server, v = _fresh_catalog_holder(monkeypatch)
    calls = []
    monkeypatch.setattr(server, "query", _counting_query(calls))
    first = server._ask_catalog()
    v[0] = 2
    second = server._ask_catalog()
    assert second is not first and len(calls) == 6
    assert server._ask_catalog() is second and len(calls) == 6


def test_one_request_rebuilds_while_the_others_use_the_last_catalog(monkeypatch):
    server, v = _fresh_catalog_holder(monkeypatch)
    calls = []
    monkeypatch.setattr(server, "query", _counting_query(calls))
    first = server._ask_catalog()
    v[0] = 2
    assert server._ask_catalog_lock.acquire(blocking=False)   # another request is rebuilding
    try:
        assert server._ask_catalog() is first and len(calls) == 3
    finally:
        server._ask_catalog_lock.release()


def test_a_failed_rebuild_keeps_the_last_catalog_and_waits_to_retry(monkeypatch):
    server, v = _fresh_catalog_holder(monkeypatch)
    monkeypatch.setattr(server, "query", _counting_query([]))
    first = server._ask_catalog()
    v[0] = 2
    attempts = []
    def boom(sql, params=None):
        attempts.append(sql)
        raise RuntimeError("db down")
    monkeypatch.setattr(server, "query", boom)
    assert server._ask_catalog() is first
    assert server._ask_catalog() is first and len(attempts) == 1


# ── handle_question's fallback when the classifier names no one ──

def test_a_name_the_classifier_missed_is_still_answered_about():
    from rag.chat_question import handle_question
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": [],
                           "professor_or_course": None, "message": None},
        retrieve_fn=lambda q: {})
    payload, code = handle_question("summarize the reviews for Lee", "user-123", deps)
    # Lee is shared, so the name goes to the pick-a-professor reply, not "search for one".
    assert code == 200 and payload["mode"] == "disambiguation" and payload["ambiguous"] == "Lee"


def test_a_named_professor_overrides_a_site_question_verdict():
    from rag.chat_question import handle_question
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": False, "status": "site_help_llm", "professors_or_courses": [],
                           "professor_or_course": None, "message": None,
                           "classified": True, "tokens_used": 10})
    payload, _ = handle_question("summarize the reviews for Lee", "user-123", deps)
    assert payload["mode"] == "disambiguation"


def test_a_failing_name_check_changes_nothing():
    from rag.chat_question import handle_question
    def boom(q, names):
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
    q = "what are the easiest English courses"
    monkeypatch.setattr(chat_question, "_handle_course_list",
                        lambda q, block, deps, log, today: ({"mode": "course_list"}, 200))
    from rag.name_resolver import Mention, resolve
    cat = build_catalog([{"slug": "ann-english", "name": "Ann English"}], [])
    at = q.index("English")
    english = Mention("English", at, at + 7, "fallback", resolve("English", cat))  # a weak name
    mentions_fn = lambda q, names: [english]
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": [],
                           "professor_or_course": None, "message": None},
        retrieve_fn=lambda q: {"kind": "course_list"},
        mentions_fn=mentions_fn)
    payload, _ = chat_question.handle_question(q, "u", deps)
    assert payload["mode"] == "course_list"


def test_a_question_naming_a_course_title_skips_site_help(q_client, monkeypatch):
    # Review finding: "data" is a help keyword, so a course asked about by its title got the
    # help prompt before any answer.
    import server
    monkeypatch.setattr(server, "_ask_catalog", lambda: TITLED_CATALOG)
    resp = q_client.post("/api/chat", json={"q": "Is Foundations of Data Science hard?"},
                         headers={"Origin": ORIGIN})
    assert resp.status_code == 401        # past site help, to the answer path


def test_a_site_question_with_a_title_part_keeps_site_help(q_client, monkeypatch):
    # Review finding: "co op" is part of a course title, and the question lost its help
    # prompt, so a signed-out user was told to sign in.
    import server
    monkeypatch.setattr(server, "_ask_catalog", lambda: TITLED_CATALOG)
    resp = q_client.post("/api/chat", json={"q": "how do I search for co-op courses"},
                         headers={"Origin": ORIGIN})
    body = resp.get_json()
    assert resp.status_code == 200 and body["mode"] == "site_help_choice"
    assert [o["id"] for o in body["options"]] == ["search"]


def test_the_server_fallback_is_strict(monkeypatch):
    # Review finding: the fallback turned any surname-like word into the professor asked about.
    import server
    monkeypatch.setattr(server, "_ask_catalog", lambda: build_catalog(
        [{"slug": s, "name": n} for s, n in (("olin-guha", "Olin Guha"), ("john-rachlin", "John Rachlin"),
                                             ("ann-spring", "Ann Spring"), ("al-green", "Al Green"))],
        [{"code": "CS3500", "name": "Object-Oriented Design"}]))
    seen = {}
    def fake_handle(q, token, deps, **kw):
        seen["named"] = deps.mentions_fn(q, [])
        return {"mode": "error", "message": "x"}, 200
    monkeypatch.setattr(server, "handle_question", fake_handle)
    monkeypatch.setattr(server, "decode_session_token", lambda tok: {"sub": "user-1"})
    server.app.config["TESTING"] = True
    with server.app.test_client() as c:
        c.post("/api/chat", json={"q": "is the green line close to campus"},
               headers={"Origin": ORIGIN})
    assert seen["named"] == []


# ── the Ask path: catalog names first, the classifier's second ──

def _people(*names):
    return [{"slug": n.lower().replace(" ", "-").replace(".", ""), "name": n} for n in names]


def _named(q, catalog):
    """What the resolver finds in q's own words: (ids, where from), "question" for what it
    is sure of, "fallback" for a surname that only reads as a name."""
    from rag.name_resolver import find_mentions
    return [(sorted(m.ids), m.source) for m in find_mentions(q, [], catalog)]


ASK = build_catalog(_people("Olin Guha", "Jung Lee", "Ann Lee", "Will Young", "Mary West"), [
    {"code": "CS 3500", "name": "Object-Oriented Design"},
    {"code": "DS 3000", "name": "Foundations of Data Science"},
    {"code": "PSYC 5000", "name": "Research Methods"},
    {"code": "SOCL 5000", "name": "Research Methods"}])


@pytest.mark.parametrize("q, want", [
    ("Is Olin Guha a good prof?", [(["olin-guha"], "question")]),
    ("olin guha reviews", [(["olin-guha"], "question")]),     # a full name needs no capitals
    ("thoughts on prof guha", [(["olin-guha"], "fallback")]),  # after a title
    ("what about Guha's exams", [(["olin-guha"], "fallback")]),  # possessive
    ("Is Foundations of Data Science hard?", [(["DS3000"], "question")]),   # a title
    ("how is Research Methods", [(["PSYC5000", "SOCL5000"], "question")]),  # shared title
    ("cs 3500 and Olin Guha's section", [(["CS3500"], "question"), (["olin-guha"], "question")]),
    ("Is Will Young good", [(["will-young"], "question")]),
    ("will young be teaching", []),                          # an everyday phrase
    ("Guha is hard?", []),                                   # first word: left to the classifier
])
def test_what_the_question_names_and_how_sure(q, want):
    assert _named(q, ASK) == want


def _entities_seen(monkeypatch, q, gate_entities):
    """The entities handle_question settles on (its cache key) for q when the classifier
    names gate_entities, on NAMES_CATALOG."""
    from rag import chat_question
    from rag.name_resolver import find_mentions
    seen = []
    monkeypatch.setattr(chat_question, "get_cached",
                        lambda q, hints, fn: seen.extend(hints) or {"mode": "answer"})
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": gate_entities,
                           "professor_or_course": None, "message": None},
        cache_get_fn=lambda key: None,
        mentions_fn=lambda q, names: find_mentions(q, names, NAMES_CATALOG))
    chat_question.handle_question(q, "user-123", deps)
    return seen


def test_the_questions_full_name_beats_the_classifiers_bare_surname(monkeypatch):
    # The classifier kept only "Lee" from "is Jung Lee hard?": that would ask which Lee.
    assert _entities_seen(monkeypatch, "is Jung Lee hard?", ["Lee"]) == ["professor:jung-lee"]


def test_a_code_the_classifier_missed_is_added_in_the_questions_order(monkeypatch):
    assert _entities_seen(monkeypatch, "is cs3500 with Olin Guha good", ["Olin Guha"]) == \
        ["course:CS3500", "professor:olin-guha"]


def test_a_surname_fallback_doesnt_add_to_the_classifiers_name(monkeypatch):
    assert _entities_seen(monkeypatch, "is CS3500 with Young hard", ["CS3500"]) == ["course:CS3500"]


def test_the_classifier_still_names_what_the_question_cant_show(monkeypatch):
    # "Guha is hard?": a first word isn't read as a name; the classifier can.
    assert _entities_seen(monkeypatch, "Guha is hard?", ["Guha"]) == ["professor:olin-guha"]


# ── review findings: everyday words, suffixes, contained titles, order, long questions ──

FINDINGS = build_catalog(
    _people("Ellen Page", "Will Smith", "Ann Smith", "John Doe Jr.", "Olin Guha", "Jung Lee"), [
        {"code": "DS 2000", "name": "Data Science"},
        {"code": "DS 3000", "name": "Foundations of Data Science"},
        {"code": "CS 3500", "name": "Object-Oriented Design"}])


@pytest.mark.parametrize("q, want", [
    ("what does the professor page say about Lee", [(["jung-lee"], "fallback")]),  # "page" is the word
    ("will smith teach CS3500 next fall?", [(["CS3500"], "question")]),            # not Will Smith
    ("Is Will Smith teaching CS3500?", [(["will-smith"], "question"), (["CS3500"], "question")]),
    ("is John Doe hard", [(["john-doe-jr"], "question")]),     # "John Doe Jr." is a Doe
    ("thoughts on Prof Doe", [(["john-doe-jr"], "fallback")]),
    ("is Data Science hard", [(["DS2000"], "question")]),      # its own course, not DS3000
    ("is Object-Oriented Design hard", [(["CS3500"], "question")]),
])
def test_review_findings_on_what_the_question_names(q, want):
    assert _named(q, FINDINGS) == want


def test_a_suffix_is_not_the_surname():
    names = FINDINGS.site_help_names()
    assert "doe" in names["surnames"] and "jr" not in names["surnames"]
    assert "john doe" in names["full_names"]


def test_a_question_past_the_gates_limit_is_not_read_for_names():
    import time
    from rag.name_resolver import find_mentions
    from rag.site_help import MAX_QUERY_LEN
    long_q = ("Is Olin Guha good for Foundations of Data Science " * 400)
    assert len(long_q) > MAX_QUERY_LEN and find_mentions(long_q, ["Olin Guha"], FINDINGS) == []
    # Review finding: the title spans grew with the cube of the words; now they are capped.
    from rag.entity_mentions import _title_spans
    start = time.perf_counter()
    _title_spans(long_q.lower().split(), FINDINGS.site_help_names())
    assert time.perf_counter() - start < 2


@pytest.mark.parametrize("classifier, q, want", [
    # Review finding: the order the question names them, not the classifier's.
    (["Jung Lee", "Guha"], "compare Guha and Jung Lee", ["professor:olin-guha", "professor:jung-lee"]),
    (["Olin Guha"], "is Olin Guha good for cs3500", ["professor:olin-guha", "course:CS3500"]),
    # A name the question doesn't spell out (the classifier fixed it) goes last.
    (["Olin Guha", "CS3500"], "is cs3500 ok with that prof", ["course:CS3500", "professor:olin-guha"]),
])
def test_the_answer_follows_the_questions_order(monkeypatch, classifier, q, want):
    assert _entities_seen(monkeypatch, q, classifier) == want
