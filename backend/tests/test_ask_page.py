"""Ask on a professor or course page: a question that names no one is about that page
(chat_question.with_page, server._ask_page)."""
import os
import time

import pytest

from rag import chat_question, chat_throttle
from rag.chat_question import with_page
from rag.name_catalog import Entity, build_catalog
from rag.name_resolver import find_mentions

CATALOG = build_catalog([{"slug": "john-rachlin", "name": "John Rachlin"},
                         {"slug": "kevin-gold", "name": "Kevin Gold"}],
                        [{"code": "CS3500", "name": "Object-Oriented Design"}])
RACHLIN = CATALOG.professors["john-rachlin"]
OOD = CATALOG.courses["CS3500"]


def _mentions(q, names, kinds=None):
    return find_mentions(q, names, CATALOG)


def test_question_naming_no_one_gets_the_page():
    assert (with_page("does he curve exams?", RACHLIN, _mentions)
            == "does he curve exams? (asked on the page for John Rachlin)")


def test_course_page_gives_code_and_title():
    assert (with_page("is the workload heavy?", OOD, _mentions)
            == "is the workload heavy? (asked on the page for CS3500 Object-Oriented Design)")


def test_question_naming_someone_is_left_alone():
    # Another professor asked from this page, or a comparison: answer what was typed.
    assert with_page("is Kevin Gold better?", RACHLIN, _mentions) == "is Kevin Gold better?"
    assert with_page("who teaches CS3500?", RACHLIN, _mentions) == "who teaches CS3500?"


def test_no_page_is_left_alone():
    assert with_page("does he curve exams?", None, _mentions) == "does he curve exams?"


def test_failed_lookup_is_left_alone():
    def boom(q, names, kinds=None):
        raise RuntimeError("catalog down")
    assert with_page("does he curve exams?", RACHLIN, boom) == "does he curve exams?"


@pytest.mark.parametrize("q", [
    "what's the hardest CS course?", "what are the easiest CS classes", "what database courses are there?",
])
def test_ranking_or_topic_listing_that_ignores_the_page_is_left_alone(q):
    # Review on #308: with the note, route_mentions found Rachlin in it and answered about him.
    assert with_page(q, RACHLIN, _mentions) == q


@pytest.mark.parametrize("q", [
    "who is the best professor for this course?", "does he teach any machine learning courses?",
])
def test_ranking_or_topic_that_points_at_the_page_still_gets_it(q):
    assert with_page(q, RACHLIN, _mentions).endswith("(asked on the page for John Rachlin)")


def test_page_that_would_pass_the_length_limit_is_left_off():
    q = "x " * 240
    assert with_page(q, RACHLIN, _mentions) == q


# ── through handle_question: the classifier and the answer see the page ──

def _block(entity):
    body = "His lectures are clear and the exams follow the homework closely. " * 3
    comments = [{"source": "rmp", "body": body}] * 4
    return {"professor_slug": entity.id, "entity_key": entity.id, "course_code": None,
            "comment_count": len(comments), "comments": comments,
            "facts": {"kind": "professor", "name": entity.name, "avg_rating": 4.7}}


def _run(question, page, previous=None, logged_answer=None, card_lines=None, facts=None, tool=None):
    """handle_question with fakes. logged_answer is what ask_log holds for the previous
    question (previous_answer's read); "raise" makes that read fail."""
    chat_throttle._reservations["daily"].clear()
    chat_throttle._reservations["minute_tokens"].clear()
    seen = {"gate": [], "entities": []}
    block = _block(RACHLIN)
    block["facts"].update(facts or {})
    gen = {"text": "Yes, students say his exams follow the homework [1].", "tokens_used": 50,
           "num_sources": 4, "source_entities": [{"professor_slug": "john-rachlin", "course_code": None}] * 4,
           "sources_comments": block["comments"], "entity_of": [0] * 4, "card_lines": card_lines}

    class Deps:
        num_keys = 3
        def query_fn(self, sql, params=None): return []
        def query_one_fn(self, sql, params=None):
            if "answer_text FROM ask_log" in sql:
                seen["answer_read"] = params
                if logged_answer == "raise":
                    raise RuntimeError("db down")
                return {"answer_text": logged_answer} if logged_answer else None
            return {"c": 0}
        def cache_get_fn(self, k): return None
        def cache_set_fn(self, k, v): pass
        def keyword_search_fn(self, q): return {"comments": [], "professors": []}
        def gate_fn(self, q):
            seen["gate"].append(q)
            # Like the classifier: it lists the names the question gives.
            names = [e.name for e in CATALOG.professors.values() if e.name in q]
            if tool is not None:
                return {"ok": True, "status": "ok", "tool": tool, "professors": names,
                        "courses": [], "message": None}
            return {"ok": True, "status": "ok", "professors_or_courses": names,
                    "professor_or_course": names[0] if names else None, "message": None}
        def mentions_fn(self, q, names, kinds=None): return find_mentions(q, names, CATALOG)
        def entity_block_fn(self, q, entity, corrected_from=None):
            seen["entities"].append(entity.id)
            seen.setdefault("searched", []).append(q)
            return block
        def retrieve_fn(self, q):
            seen.setdefault("listing", []).append(q)
            return {}
        def generate_fn(self, q, blks, **kw):
            seen["generate_kw"] = kw
            return gen
        def usage_alert_fn(self): pass
        def generate_course_list_fn(self, topic, courses): return {"text": "", "tokens_used": 0}
        def generate_course_ranking_fn(self, *a): return {"text": "", "tokens_used": 0}
        def conduct_check_fn(self, answer): return {"conduct_claim": False, "error": False, "tokens_used": 0}
        @staticmethod
        def log_fn(sql, params): seen.setdefault("logged", []).append(params)

    kwargs = {"page": page} if page is not None else {}
    if previous is not None:
        kwargs["previous"] = previous
    payload, status = chat_question.handle_question(question, "sess-page", Deps(), **kwargs)
    assert status == 200
    return payload, seen


def test_pronoun_question_on_a_page_is_answered_about_it():
    payload, seen = _run("does he curve exams?", RACHLIN)
    assert seen["gate"] == ["does he curve exams? (asked on the page for John Rachlin)"]
    assert seen["entities"] == ["john-rachlin"]
    assert payload["mode"] == "question"


def test_same_question_off_any_page_is_not():
    payload, seen = _run("does he curve exams?", None)
    assert seen["gate"] == ["does he curve exams?"]
    assert seen["entities"] == []
    assert payload["mode"] != "question"


@pytest.mark.parametrize("tool", [None, "course_search"])
def test_course_ranking_on_a_professor_page_is_not_about_the_professor(tool):
    # Review on #308: both routes answered with a card about Rachlin.
    payload, seen = _run("what's the hardest CS course?", RACHLIN, tool=tool)
    assert seen["gate"] == ["what's the hardest CS course?"]
    assert seen["entities"] == []
    assert seen["listing"] == ["what's the hardest CS course?"]


# ── the route: page in the request body ──

_JWT_SECRET = "test-secret"


@pytest.fixture
def client(monkeypatch):
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    os.environ.setdefault("JWT_SECRET", _JWT_SECRET)
    import server
    monkeypatch.setattr(server, "_get_pool",
                        lambda: (_ for _ in ()).throw(AssertionError("no DB in test")), raising=False)
    monkeypatch.setattr(server, "_ask_catalog", lambda: CATALOG)
    seen = {}

    def _capture(q, session_token, deps, **kwargs):
        seen.update(kwargs)
        return {"mode": "question", "answer": "ok", "disclaimer": "AI-generated."}, 200
    monkeypatch.setattr(server, "handle_question", _capture)
    return server.app.test_client(), seen


def _headers():
    import jwt as pyjwt
    token = pyjwt.encode({"sub": "user-123", "email": "t@northeastern.edu",
                          "iss": "ratemyhusky", "aud": "ratemyhusky-web",
                          "exp": int(time.time()) + 3600}, _JWT_SECRET, algorithm="HS256")
    return {"Origin": "http://localhost:5173", "Authorization": "Bearer " + token}


@pytest.mark.parametrize("page,expected", [
    ({"professor": "john-rachlin"}, RACHLIN),
    ({"course": "cs 3500"}, OOD),
])
def test_route_passes_the_catalog_entity(client, page, expected):
    c, seen = client
    resp = c.post("/api/chat", json={"q": "is the workload heavy?", "page": page}, headers=_headers())
    assert resp.status_code == 200
    assert seen["page"] == expected


@pytest.mark.parametrize("page", [
    {"professor": "nobody-here"},          # not in the catalog
    {"professor": "John Rachlin"},         # not a slug
    {"course": "X" * 40},                  # too long to be a code
    "john-rachlin",                        # not an object
    {"professor": 3},
])
def test_route_ignores_a_bad_page(client, page):
    c, seen = client
    resp = c.post("/api/chat", json={"q": "is the workload heavy?", "page": page}, headers=_headers())
    assert resp.status_code == 200
    assert "page" not in seen


def test_route_without_a_page_passes_none(client):
    c, seen = client
    c.post("/api/chat", json={"q": "is the workload heavy?"}, headers=_headers())
    assert "page" not in seen
