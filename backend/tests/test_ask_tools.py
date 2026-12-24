"""Ask's classifier tools (llm_adapter.ASK_TOOLS), each run apart in chat_question:
professor_info and course_info look the classifier's names up only as the kind it listed,
course_teachers lists a course's rated professors without a synth call, and course_search
lists or ranks courses. Whatever the tool, the question's exact names (codes, full names,
whole titles) are found, and an exact professor name overrides a tool that answers without
one (chat_question.route_mentions)."""
import types

import pytest

from rag import chat_question
from rag.chat_throttle import SYNTH_STATUSES, UNCOUNTED_STATUSES
from rag.name_catalog import build_catalog
from rag.name_resolver import find_mentions
from tests.name_catalog_fixture import CAT, COURSES, PROFESSORS
from tests.test_chat_question import _auth_headers, q_client  # noqa: F401  (fixture)

ENGLISH_CAT = build_catalog(PROFESSORS + [{"slug": "ann-english", "name": "Ann English"}],
                            COURSES, ())

CS3500_FACTS = {
    "kind": "course", "code": "CS3500", "name": "Object-Oriented Design",
    "instructor_breakdown": [
        {"name": "Ben Lerner", "slug": "ben-lerner", "rating": 3.1, "difficulty": 4.6,
         "last_reviewed": "2025-04-01"},
        {"name": "Amit Shesh", "slug": "amit-shesh", "rating": 4.4, "difficulty": 3.9,
         "last_reviewed": "2025-12-10"},
        {"name": "Nick Brown", "slug": "nick-brown", "rating": 3.8, "difficulty": None,
         "last_reviewed": ""},
    ],
}


def _no_results(banner):
    """banner as shown over no results: this file's keyword search finds nothing."""
    return banner.replace(" Showing keyword results.", " No matching comments found.")


def _deps(tool, professors=(), courses=(), catalog=CAT, **over):
    logged, built, looked_up = [], [], []

    def mentions_fn(q, names, kinds=None):
        looked_up.append((list(names), kinds))
        return find_mentions(q, names, catalog, kinds=kinds)

    def entity_block_fn(q, entity, corrected_from=None):
        built.append(entity.id)
        return {"professor_slug": entity.id if entity.kind == "professor" else None,
                "course_code": entity.id if entity.kind == "course" else None,
                "entity_key": entity.id, "facts": {}, "comments": [], "comment_count": 0}

    def no_synth(*a, **k):
        raise AssertionError("this tool makes no synth call")

    fns = dict(
        num_keys=1,
        log_fn=lambda sql, params: logged.append(params),
        query_one_fn=lambda sql, params=(): {"c": 0},
        cache_get_fn=lambda key: None,
        cache_set_fn=lambda key, value: None,
        keyword_search_fn=lambda q: {"comments": [], "professors": []},
        gate_fn=lambda q: {"ok": True, "status": "ok", "tool": tool,
                           "professors": list(professors), "courses": list(courses),
                           "professors_or_courses": list(professors) + list(courses),
                           "message": None, "classified": True, "tokens_used": 0},
        mentions_fn=mentions_fn,
        entity_block_fn=entity_block_fn,
        retrieve_fn=lambda q: {},
        course_facts_fn=lambda code: CS3500_FACTS if code == "CS3500" else {},
        generate_fn=no_synth,
    )
    fns.update(over)
    deps = types.SimpleNamespace(**fns)
    deps.logged, deps.built, deps.looked_up = logged, built, looked_up
    return deps


def _ask(monkeypatch, deps, q):
    monkeypatch.setattr(chat_question, "global_budget_hit", lambda *a, **k: False)
    return chat_question.handle_question(q, "user-123", deps)


def _status(deps):
    return deps.logged[-1][3]


# ── course_search ──

def test_course_search_lists_courses_even_with_a_professor_named_like_the_subject(monkeypatch):
    # The review finding: "English" is a surname too, but course_search never looks names up.
    monkeypatch.setattr(chat_question, "_handle_course_list",
                        lambda q, block, deps, log, today: ({"mode": "course_list"}, 200))
    deps = _deps("course_search", professors=["English"], catalog=ENGLISH_CAT,
                 retrieve_fn=lambda q: {"kind": "course_list", "topic": "english", "courses": []})
    payload, _ = _ask(monkeypatch, deps, "what are the easiest English courses")
    assert payload["mode"] == "course_list"
    # Only the question's exact names are looked for (none here); no classifier name.
    assert deps.looked_up == [([], ())] and deps.built == []


def test_course_search_ranks_courses_without_a_name_lookup(monkeypatch):
    monkeypatch.setattr(chat_question, "_handle_course_ranking",
                        lambda q, block, deps, log, today: ({"mode": "course_list", "ranked": True}, 200))
    deps = _deps("course_search", retrieve_fn=lambda q: {"kind": "course_ranking"})
    payload, _ = _ask(monkeypatch, deps, "which is the hardest Hill course")
    assert payload.get("ranked") and deps.looked_up == [([], ())]


def test_course_search_with_nothing_found_says_so_and_names_no_one(monkeypatch):
    deps = _deps("course_search", catalog=ENGLISH_CAT)
    payload, _ = _ask(monkeypatch, deps, "what are the easiest English courses")
    # Nothing found by the keyword fallback either: the banner drops its promise of results.
    want = chat_question.NO_COURSES_BANNER.replace(" Showing keyword results.",
                                                   " No matching comments found.")
    assert (payload["mode"], payload["banner"]) == ("out_of_scope", want)
    assert deps.built == []


def test_course_search_with_an_exact_professor_name_answers_about_them(monkeypatch):
    # "A named professor wins over a ranking": the exact name beats the classifier's tool.
    def ranking(*a):
        raise AssertionError("an exact professor name wins over the ranking")
    monkeypatch.setattr(chat_question, "_handle_course_ranking", ranking)
    deps = _deps("course_search", retrieve_fn=lambda q: {"kind": "course_ranking"})
    _ask(monkeypatch, deps, "which CS course did Will Smith call hardest")
    assert deps.built == ["will-smith"]


def test_course_search_keeps_an_exact_course_the_question_names():
    gate = {"ok": True, "tool": "course_search", "professors": [], "courses": []}
    tool, mentions = chat_question.route_mentions(
        gate, lambda names, kinds: find_mentions("courses like CS3500", names, CAT, kinds=kinds))
    assert tool == "course_search"
    assert [sorted(m.ids) for m in mentions] == [["CS3500"]]


@pytest.mark.parametrize("q", ["courses like CS3500", "courses like Object-Oriented Design"])
def test_course_search_with_no_listing_answers_about_an_exact_course(monkeypatch, q):
    # The exact name beats the classifier: with no listing, the named course is answered
    # about instead of "Couldn't find courses for that".
    deps = _deps("course_search")
    payload, _ = _ask(monkeypatch, deps, q)
    assert deps.built == ["CS3500"]
    assert payload.get("banner") != chat_question.NO_COURSES_BANNER


def test_course_search_listing_wins_over_an_exact_course(monkeypatch):
    monkeypatch.setattr(chat_question, "_handle_course_ranking",
                        lambda q, block, deps, log, today: ({"mode": "course_list", "ranked": True}, 200))
    deps = _deps("course_search", retrieve_fn=lambda q: {"kind": "course_ranking"})
    payload, _ = _ask(monkeypatch, deps, "is CS3500 the hardest CS course")
    assert payload.get("ranked") and deps.built == []


# ── professor_info / course_info ──

def test_professor_info_looks_a_listed_name_up_only_as_a_professor(monkeypatch):
    # "Oriented Design" is part of a course title (a loose match), never a professor.
    deps = _deps("professor_info", professors=["Oriented Design"])
    payload, _ = _ask(monkeypatch, deps, "is Oriented Design good")
    assert payload["mode"] == "out_of_scope" and deps.built == []


def test_an_exact_course_title_beats_the_classifier_calling_it_a_professor(monkeypatch):
    deps = _deps("professor_info", professors=["Data Science"])
    _ask(monkeypatch, deps, "is Data Science good")
    assert deps.built == ["DS2000"]


def test_course_info_never_finds_a_professor(monkeypatch):
    # "Hall" is Judith Hall's surname; as a course it is no one.
    deps = _deps("course_info", courses=["Hall"])
    payload, _ = _ask(monkeypatch, deps, "how hard is Hall")
    assert payload["mode"] == "out_of_scope" and deps.built == []


def test_course_info_still_finds_an_exact_professor_name_the_classifier_left_out(monkeypatch):
    deps = _deps("course_info", courses=["Data Science"])
    _ask(monkeypatch, deps, "is Data Science with Will Smith hard")
    assert deps.built == ["DS2000", "will-smith"]
    assert deps.looked_up[0] == ([("Data Science", "course")], ("course",))  # [0]: the keyword fallback looks names up again


def test_professor_info_still_finds_a_course_code_the_classifier_left_out(monkeypatch):
    deps = _deps("professor_info", professors=["Olin Guha"])
    _ask(monkeypatch, deps, "is Olin Guha good for CS3500")
    assert deps.built == ["olin-guha", "CS3500"]


def test_course_info_reads_no_surname_out_of_the_question(monkeypatch):
    # A bare surname is a loose reading, which only professor tools make.
    deps = _deps("course_info", courses=["CS3500"])
    _ask(monkeypatch, deps, "is CS3500 with Hall hard")
    assert deps.built == ["CS3500"]


def test_professor_info_with_a_listed_course_looks_up_both(monkeypatch):
    deps = _deps("professor_info", professors=["Olin Guha"], courses=["CS3500"])
    _ask(monkeypatch, deps, "is Olin Guha good for CS3500")
    assert deps.built == ["olin-guha", "CS3500"]


def test_professor_info_answers_a_professor_named_like_a_subject(monkeypatch):
    deps = _deps("professor_info", professors=["English"], catalog=ENGLISH_CAT)
    _ask(monkeypatch, deps, "is Professor English a hard grader")
    assert deps.built == ["ann-english"]


# ── course_teachers ──

def test_course_teachers_lists_the_rated_professors_best_first_without_a_synth(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, code = _ask(monkeypatch, deps, "who teaches CS3500")
    assert code == 200 and payload["mode"] == "course_teachers"
    assert payload["course_code"] == "CS3500"
    assert [t["slug"] for t in payload["teachers"]] == ["amit-shesh", "nick-brown", "ben-lerner"]
    assert "not this term's schedule" in payload["message"]
    assert _status(deps) == chat_question.TEACHERS_STATUS
    assert deps.built == [] and deps.looked_up == [([("CS3500", "course")], ("course",))]


@pytest.mark.parametrize("q, order", [
    ("who is the easiest professor for CS3500", ["amit-shesh", "ben-lerner", "nick-brown"]),
    ("hardest professor for CS3500", ["ben-lerner", "amit-shesh", "nick-brown"]),
    ("worst professor for CS3500", ["ben-lerner", "nick-brown", "amit-shesh"]),
    ("Who is the easier professor for CS3500?", ["amit-shesh", "ben-lerner", "nick-brown"]),
    ("which prof is harder for CS3500", ["ben-lerner", "amit-shesh", "nick-brown"]),
    ("who is better for CS3500", ["amit-shesh", "nick-brown", "ben-lerner"]),
    ("what professor should I avoid for CS3500", ["ben-lerner", "nick-brown", "amit-shesh"]),
])
def test_course_teachers_orders_by_the_ranking_word(monkeypatch, q, order):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, _ = _ask(monkeypatch, deps, q)
    assert [t["slug"] for t in payload["teachers"]] == order


def test_course_teachers_ranks_a_score_from_few_ratings_below_one_from_many(monkeypatch):
    breakdown = [
        {"name": "Few Five", "slug": "few-five", "rating": 5.0, "difficulty": 2.0, "num_ratings": 4},
        {"name": "Many Good", "slug": "many-good", "rating": 4.8, "difficulty": 4.0, "num_ratings": 90},
        {"name": "Many Low", "slug": "many-low", "rating": 3.0, "difficulty": 4.5, "num_ratings": 120},
    ]
    deps = _deps("course_teachers", courses=["CS3500"],
                 course_facts_fn=lambda code: dict(CS3500_FACTS, instructor_breakdown=breakdown))
    payload, _ = _ask(monkeypatch, deps, "best professor for CS3500")
    assert [t["slug"] for t in payload["teachers"]] == ["many-good", "few-five", "many-low"]
    assert payload["teachers"][1]["rating"] == 5.0


def test_course_teachers_reads_no_surname_out_of_the_question(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, _ = _ask(monkeypatch, deps, "does Hall teach CS3500")
    assert payload["mode"] == "course_teachers" and payload["course_code"] == "CS3500"


def test_course_teachers_with_an_exact_professor_name_answers_about_them(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, _ = _ask(monkeypatch, deps, "does Will Smith teach CS3500")
    assert payload["mode"] != "course_teachers"
    assert deps.built == ["will-smith", "CS3500"]


@pytest.mark.parametrize("gate, route", [
    ({"ok": True, "tool": "course_search", "professors": [], "courses": []}, "course_search"),
    ({"ok": True, "tool": "course_teachers", "professors": [], "courses": ["CS3500"]},
     "course_teachers"),
])
def test_route_mentions_keeps_a_course_tool_without_an_exact_professor(gate, route):
    tool, _m = chat_question.route_mentions(
        gate, lambda names, kinds: find_mentions("hardest CS3500 for Hall", names, CAT, kinds=kinds))
    assert tool == route


def test_course_teachers_asks_which_course_a_shared_title_means(monkeypatch):
    deps = _deps("course_teachers", courses=["Discrete Structures"])
    payload, _ = _ask(monkeypatch, deps, "who teaches Discrete Structures")
    assert payload["mode"] == "disambiguation"
    assert [m["pick"] for m in payload["matches"]] == ["CS1800", "CS5002"]
    assert _status(deps) == "ambiguous"


def test_course_teachers_for_an_unknown_course_says_so(monkeypatch):
    deps = _deps("course_teachers", courses=["Basket Weaving"])
    payload, _ = _ask(monkeypatch, deps, "who teaches Basket Weaving")
    assert (payload["mode"], payload["banner"]) == ("out_of_scope", _no_results(chat_question.NO_COURSE_BANNER))


def test_course_teachers_with_no_ratings_says_so(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"],
                 course_facts_fn=lambda code: dict(CS3500_FACTS, instructor_breakdown=[]))
    payload, _ = _ask(monkeypatch, deps, "who teaches CS3500")
    assert payload["teachers"] == [] and payload["message"].startswith("No professor has ratings")


def test_course_teachers_reports_an_unreadable_catalog_as_our_failure(monkeypatch):
    def no_catalog(q, names, kinds=None):
        raise RuntimeError("Ask's name catalog is unavailable")
    deps = _deps("course_teachers", courses=["CS3500"], mentions_fn=no_catalog)
    payload, _ = _ask(monkeypatch, deps, "who teaches CS3500")
    assert payload["banner"] == _no_results(chat_question.NAMES_ERROR_BANNER)
    assert _status(deps) == chat_question.NAMES_ERROR


def test_a_teachers_reply_counts_toward_the_cap_but_not_the_synth_budget():
    assert chat_question.TEACHERS_STATUS not in UNCOUNTED_STATUSES
    assert chat_question.TEACHERS_STATUS not in SYNTH_STATUSES


# ── tool_lookup: what handle_question (and the name evals) look names up as ──

@pytest.mark.parametrize("gate, want", [
    ({"ok": True, "tool": "professor_info", "professors": ["Guha", " "], "courses": ["CS3500"]},
     ("professor_info", [("Guha", "professor"), ("CS3500", "course")], ("professor", "course"))),
    ({"ok": True, "tool": "course_teachers", "professors": [], "courses": ["CS3500"]},
     ("course_teachers", [("CS3500", "course")], ("course",))),
    ({"ok": True, "tool": "course_info", "professors": ["A", "B"], "courses": []},
     ("course_info", [("A", "professor"), ("B", "professor")], ("course", "professor"))),
    ({"ok": True, "tool": "course_search", "professors": ["English"], "courses": []},
     ("course_search", [], ())),
    ({"ok": True, "tool": "made_up", "professors_or_courses": ["Guha", 3]},
     (None, ["Guha"], None)),
    ({"ok": True, "professor_or_course": "CS3500"}, (None, ["CS3500"], None)),
])
def test_tool_lookup(gate, want):
    assert chat_question.tool_lookup(gate) == want


# ── no tool: the old reading of names as either kind still works ──

def test_a_reply_without_a_tool_reads_names_as_either_kind(monkeypatch):
    deps = _deps(None, professors=[], courses=[])
    deps.gate_fn = lambda q: {"ok": True, "status": "ok", "professors_or_courses": ["CS3500"],
                              "professor_or_course": "CS3500", "message": None}
    _ask(monkeypatch, deps, "is CS3500 hard")
    assert deps.built == ["CS3500"] and deps.looked_up[0] == (["CS3500"], None)  # [0]: the keyword fallback looks names up again


def test_the_server_wires_the_course_tools(monkeypatch, q_client):  # noqa: F811
    import server
    seen = {}

    def _capture(q, session_token, deps):
        seen["deps"] = deps
        return {"mode": "error", "message": "x"}, 200
    monkeypatch.setattr(server, "handle_question", _capture)
    monkeypatch.setattr(server, "_ask_catalog", lambda: CAT)
    q_client.post("/api/chat", json={"q": "who teaches CS3500", "skip_help": True},
                  headers=_auth_headers())
    deps = seen["deps"]
    assert callable(deps.course_facts_fn)
    found = deps.mentions_fn("is Hall hard", [("Hall", "course")], ("course",))
    assert found == [] or all(m.resolution.kind != "professor" for m in found)


def test_course_teachers_orders_by_the_ranking_word_said_first(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, _ = _ask(monkeypatch, deps, "who is the easiest and best professor for CS3500")
    assert [t["slug"] for t in payload["teachers"]] == ["amit-shesh", "ben-lerner", "nick-brown"]


def test_course_teachers_says_when_it_shows_one_of_two_courses(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500", "DS2000"])
    payload, _ = _ask(monkeypatch, deps, "who teaches CS3500 and DS2000")
    assert payload["course_code"] == "CS3500"
    assert payload["message"].endswith("This shows CS3500 only: ask about DS2000 separately.")


def test_course_teachers_with_one_course_adds_no_note(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500"])
    payload, _ = _ask(monkeypatch, deps, "who teaches CS3500")
    assert "separately" not in payload["message"]


def test_a_course_tool_that_finds_no_one_still_tries_a_ranking(monkeypatch):
    # The classifier's course_info for "hardest CS class" lists "CS class", which is no course.
    monkeypatch.setattr(chat_question, "_handle_course_ranking",
                        lambda q, block, deps, log, today: ({"mode": "course_list", "ranked": True}, 200))
    deps = _deps("course_info", courses=["CS class"], retrieve_fn=lambda q: {"kind": "course_ranking"})
    payload, _ = _ask(monkeypatch, deps, "hardest CS class")
    assert payload.get("ranked")


def test_a_tool_that_found_someone_never_tries_a_listing(monkeypatch):
    def no_listing(q):
        raise AssertionError("a found name answers; no listing is tried")
    deps = _deps("course_info", courses=["CS3500"], retrieve_fn=no_listing)
    _ask(monkeypatch, deps, "what are the hardest parts of CS3500")
    assert deps.built == ["CS3500"]


def test_course_teachers_that_finds_no_course_still_tries_a_ranking(monkeypatch):
    monkeypatch.setattr(chat_question, "_handle_course_ranking",
                        lambda q, block, deps, log, today: ({"mode": "course_list", "ranked": True}, 200))
    deps = _deps("course_teachers", courses=["CS classes"],
                 retrieve_fn=lambda q: {"kind": "course_ranking"})
    payload, _ = _ask(monkeypatch, deps, "best professors for CS classes")
    assert payload.get("ranked")


def test_course_teachers_with_no_listing_either_says_it_found_no_course(monkeypatch):
    deps = _deps("course_teachers", courses=["Basket Weaving"], retrieve_fn=lambda q: {})
    payload, _ = _ask(monkeypatch, deps, "who teaches Basket Weaving")
    assert payload["banner"] == _no_results(chat_question.NO_COURSE_BANNER)


def test_course_teachers_with_two_courses_and_a_named_professor_answers_about_them(monkeypatch):
    deps = _deps("course_teachers", courses=["CS3500", "DS2000"])
    payload, _ = _ask(monkeypatch, deps, "who teaches CS3500 and DS2000, is Will Smith one of them")
    assert payload["mode"] != "course_teachers" and deps.built == ["CS3500", "will-smith"]
