"""Ask's suggested questions: the route, and that each one reads as about the page or as a
follow-up to the answer before it."""

import pytest

from rag import ask_suggest
from rag.chat_question import _rank_word, is_follow_up, with_previous
from tests.name_catalog_fixture import CAT
from tests.test_chat_question import q_client  # noqa: F401  (fixture)


@pytest.mark.parametrize("q", [q for _t, _p, q in ask_suggest.TOPICS] + [ask_suggest.BEST_FOR_COURSE])
def test_every_suggestion_is_a_follow_up_that_names_no_one(q):
    assert is_follow_up(q)
    assert with_previous(q, "is Olin Guha good?", lambda q, names: []) == f"is Olin Guha good? Follow-up: {q}"


def test_a_follow_up_s_own_ranking_word_wins():
    assert _rank_word("best professor for CS3800 Follow-up: Who is the easiest professor for this course?") == (
        "difficulty", "asc")
    assert _rank_word("best professor for CS3800 Follow-up: Is the workload heavy?") == ("rating", "desc")
    assert _rank_word("is the workload heavy?") is None


@pytest.fixture
def server_mod(monkeypatch, q_client):  # noqa: F811
    import server
    monkeypatch.setattr(server, "_ask_catalog", lambda: CAT)
    store = {}
    monkeypatch.setattr(server, "cache_get", store.get)
    monkeypatch.setattr(server, "cache_set", store.__setitem__)
    return server, q_client, store


def test_route_suggests_for_a_professor_and_caches(monkeypatch, server_mod):
    server, client, store = server_mod
    calls = []
    monkeypatch.setattr(server.ask_suggest, "suggestions",
                        lambda kind, i, *a: calls.append((kind, i)) or ["How are the exams?"])
    for _ in range(2):
        r = client.get("/api/ask/suggestions?professor=olin-guha")
        assert r.status_code == 200 and r.get_json() == {"questions": ["How are the exams?"]}
    assert calls == [("professor", "olin-guha")]


@pytest.mark.parametrize("query", ["professor=nobody-here", "professor=olin-guha&course=CS3500", "", "course=" + "X" * 40])
def test_route_gives_nothing_for_an_unknown_or_unclear_page(monkeypatch, server_mod, query):
    server, client, _ = server_mod
    monkeypatch.setattr(server.ask_suggest, "suggestions",
                        lambda *a: (_ for _ in ()).throw(AssertionError("not called")))
    r = client.get(f"/api/ask/suggestions?{query}")
    assert r.status_code == 200 and r.get_json() == {"questions": []}


def test_route_survives_a_failed_read(monkeypatch, server_mod):
    server, client, store = server_mod

    def broken(*a):
        raise RuntimeError("db down")
    monkeypatch.setattr(server.ask_suggest, "suggestions", broken)
    r = client.get("/api/ask/suggestions?professor=olin-guha")
    assert r.get_json() == {"questions": []} and store == {}


def _pattern(topic):
    import re
    (p,) = [p for t, p, _q in ask_suggest.TOPICS if t == topic]
    return re.compile(p.replace(r"\m", r"\b").replace(r"\M", r"\b"), re.I)   # Postgres word edges


@pytest.mark.parametrize("topic, comment, hit", [
    ("projects", "the group projects were a lot", True),
    ("projects", "one team project at the end", True),
    ("projects", "join a study group for the exams", False),
    ("projects", "office hours groups were helpful", False),
    ("grading", "the grading is fair", True),
    ("grading", "a harsh grader", True),
    ("grading", "he grades harshly", True),
    ("grading", "uses gradingscope for homework", False),
])
def test_topic_patterns(topic, comment, hit):
    assert bool(_pattern(topic).search(comment)) == hit
