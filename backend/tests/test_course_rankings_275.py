"""Issue 275: course rankings and listings.
- "electives" is a ranking word's noun too, and "easiest" always ranks by difficulty.
- A topic question returns a list of matching courses, not a "which one?" prompt.
- A professor with too few ratings for a course isn't ranked first, and each shows its count."""
import types

import pytest

from rag import chat_question
from rag.chat_question import TEACHER_MIN_RATINGS, handle_question
from rag.chat_retrieve import is_course_topic_query, parse_course_superlative
from rag.name_catalog import build_catalog
from rag.name_resolver import find_mentions


@pytest.mark.parametrize("q, want", [
    ("what are the easiest cs electives", ("CS", "difficulty", "asc")),
    ("hardest CS elective?", ("CS", "difficulty", "desc")),
    ("what are the best easiest cs classes", ("CS", "difficulty", "asc")),
    ("what are the easiest cs classes", ("CS", "difficulty", "asc")),
    ("top rated math courses", ("MATH", "rating", "desc")),
])
def test_superlatives(q, want):
    got = parse_course_superlative(q)
    assert (got["subject"], got["metric"], got["direction"]) == want


@pytest.mark.parametrize("q, topic", [
    ("what courses are there about machine learning", "machine learning"),
    ("are there classes on databases", "databases"),
    ("what courses does northeastern offer about robotics", "robotics"),
    ("courses about machine learning", "machine learning"),
])
def test_topic_questions(q, topic):
    assert is_course_topic_query(q) == topic


ML = [{"code": "CS6140", "name": "Machine Learning"}, {"code": "DS4400", "name": "Machine Learning"}]
CATALOG = build_catalog([{"slug": "olin-guha", "name": "Olin Guha"}],
                        ML + [{"code": "CS3800", "name": "Theory of Computation"}])


def _deps(tool, courses=(), professors=(), **over):
    fns = dict(
        num_keys=1, log_fn=lambda sql, params: None, query_one_fn=lambda sql, params=(): {"c": 0},
        cache_get_fn=lambda key: None, cache_set_fn=lambda key, value: None,
        keyword_search_fn=lambda q: {"comments": [], "professors": []},
        gate_fn=lambda q: {"ok": True, "status": "ok", "tool": tool, "professors": list(professors),
                           "courses": list(courses),
                           "professors_or_courses": list(professors) + list(courses),
                           "message": None, "classified": True, "tokens_used": 0},
        mentions_fn=lambda q, names, kinds=None: find_mentions(q, names, CATALOG, kinds=kinds),
        retrieve_fn=lambda q: {"kind": "course_list", "topic": is_course_topic_query(q),
                               "courses": [{"code": f"CS{6140 + i}", "name": "ML"} for i in range(8)]},
        generate_course_list_fn=lambda topic, courses: {"text": f"{len(courses)} courses.", "tokens_used": 10},
        conduct_check_fn=lambda a: {"conduct_claim": False, "error": False, "tokens_used": 0})
    fns.update(over)
    return types.SimpleNamespace(**fns)


@pytest.mark.parametrize("tool, courses", [("course_search", ()), ("course_info", ("machine learning",)),
                                           (None, ("machine learning",))])
def test_a_topic_question_lists_courses_instead_of_asking_which(tool, courses):
    payload, _ = handle_question("what courses are there about machine learning", "acct",
                                 _deps(tool, courses=courses))
    assert payload["mode"] == "course_list" and len(payload["courses"]) > 2


def test_a_topic_question_naming_a_professor_is_about_the_professor():
    called = []
    payload, _ = handle_question("which CS classes does Olin Guha teach", "acct",
                                 _deps("professor_info", professors=("Olin Guha",),
                                       retrieve_fn=lambda q: called.append(q) or {},
                                       entity_block_fn=lambda *a, **k: {}))
    assert called == [] and payload["mode"] != "course_list"


def test_a_professor_with_one_rating_is_not_ranked_first_and_counts_are_shown():
    facts = {"code": "CS3800", "name": "Theory of Computation", "instructor_breakdown": [
        {"name": "Eric Miles", "slug": "eric-miles", "rating": 5.0, "difficulty": 2.0, "num_ratings": 1},
        {"name": "Thomas Wahl", "slug": "thomas-wahl", "rating": 5.0, "difficulty": 3.0, "num_ratings": 2},
        {"name": "Zhengzhong Jin", "slug": "zhengzhong-jin", "rating": 4.89, "difficulty": 3.4, "num_ratings": 9},
        {"name": "Walter Schnyder", "slug": "walter-schnyder", "rating": 1.48, "difficulty": 4.5, "num_ratings": 64}]}
    deps = _deps("course_teachers", courses=("CS 3800",), course_facts_fn=lambda code: facts)
    payload, _ = handle_question("best professor for CS 3800", "acct", deps)
    names = [t["name"] for t in payload["teachers"]]
    # Few ratings sort last; among them, 5.0 from 2 ratings ranks above 5.0 from 1.
    assert names == ["Zhengzhong Jin", "Walter Schnyder", "Thomas Wahl", "Eric Miles"]
    assert all(isinstance(t["num_ratings"], int) for t in payload["teachers"])
    assert f"fewer than {TEACHER_MIN_RATINGS} ratings" in payload["message"]


@pytest.mark.parametrize("q, code", [
    ("Is CS 3800 harder than other classes in Khoury?", "CS 3800"),
    ("how does Theory of Computation compare to other courses on design", None),
])
def test_a_question_about_one_course_is_not_turned_into_a_listing(q, code):
    # Review finding: a topic phrase must not override a course the question names exactly.
    called = []
    deps = _deps("course_info", courses=(code,) if code else ("Theory of Computation",),
                 retrieve_fn=lambda q: called.append(q) or {"kind": "course_list", "topic": "x",
                                                            "courses": [{"code": "CS1", "name": "x"}] * 3},
                 entity_block_fn=lambda *a, **k: {})
    payload, _ = handle_question(q, "acct", deps)
    assert payload["mode"] != "course_list"


@pytest.mark.parametrize("q, want", [
    ("which CS class is easier", ("CS", "difficulty", "asc")),
    ("what are the harder cs courses", ("CS", "difficulty", "desc")),
    ("which CS classes should I avoid", ("CS", "rating", "asc")),
    ("better math courses to take", ("MATH", "rating", "desc")),
    ("which is the better CS class", ("CS", "rating", "desc")),
    ("hardest CS course other than CS3500", ("CS", "difficulty", "desc")),
])
def test_comparatives_beside_the_noun_rank(q, want):
    got = parse_course_superlative(q)
    assert (got["subject"], got["metric"], got["direction"]) == want


@pytest.mark.parametrize("q", [
    # Review finding: everyday comparatives in questions that aren't rankings.
    "what's a better way to study for a CS class",
    "how do I avoid falling behind in a CS course",
    "how can I do better in my math class",
    "is it easier to take a CS course in the summer",
    "how do I avoid a bad grade in a math course",
    "what makes the exams harder in a CS class",
    # Second pass: a comparison against a subject is about the one course.
    "is CS3500 harder than CS classes?",
    "is MATH1341 harder than calc classes",
    "are CS classes easier than math classes",
    # Third pass: two courses compared, with "than" after the noun or two codes.
    "is CS3500 an easier CS class than CS3800?",
    "is CS3500 a harder CS class than CS2510",
    "which CS class is easier, CS3500 or CS3000?",
])
def test_everyday_comparatives_are_not_rankings(q):
    assert parse_course_superlative(q) is None


def test_an_avoid_ranking_calls_the_first_course_the_lowest_rated():
    from rag.chat_answer import generate_course_ranking
    seen = {}
    class A:
        def synthesize(self, system, user, max_tokens=None):
            seen["user"] = user
            return {"text": "CS1 is the lowest-rated CS course.", "tokens_used": 1}
    generate_course_ranking("CS", "rating", "asc", [{"code": "CS1", "name": "x", "value": 2.0, "responses": 9}], A())
    assert "lowest-rated" in seen["user"] and "highest-rated" not in seen["user"]


def test_the_prompt_and_the_top_pick_badge_use_one_threshold():
    # Review finding: the prompt allowed a pick from 5 ratings, the badge needed 10.
    from rag import chat_answer
    assert chat_question.PICK_MIN_RATINGS is chat_answer.PICK_MIN_RATINGS
    assert f"never pick one with fewer than {chat_answer.PICK_MIN_RATINGS}" in chat_answer._RULES
    assert f"at least {chat_answer.PICK_MIN_RATINGS} ratings, end with a line naming it: PICK" in chat_answer.CARDS_SYSTEM_PROMPT
